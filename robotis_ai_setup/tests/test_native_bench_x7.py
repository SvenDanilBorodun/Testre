# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""X7's tools (spec B, B02 acceptance 7): the analyzer reproduces the research, the program is the product's,
the recorders only listen.

The synthetic recording (``native/bench/x7/fixtures/research_today_vc``, written by ``make_x7_fixture.py``) is
the smooth-motion research's own simulation of today's driver (``sim/program_path2.py``: executor ``today``,
planner ``vc``, the nominal servo) for the research's sixteen legs, chained into a program at tempo 1 and 2: the
commanded legs as the server publishes them, the research's executed path as the driver's 50 Hz encoders with
header stamps, and every leg's ``d_min`` and ``sweep`` computed by the research's own functions on the research's
own trace. ``x7_analyze.py`` must split the legs exactly and reproduce both within 0.2 mm.
"""

from __future__ import annotations

import ast
import io
import json
import math
import os
import re
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_BENCH = os.path.join(_REPO, "native", "bench")
_X7 = os.path.join(_BENCH, "x7")
for _p in (_BENCH, _X7, os.path.join(_REPO, "native", "protocol")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import reference_paths  # noqa: E402

try:
    import numpy as np
except ImportError:
    np = None
try:
    import yaml
except ImportError:
    yaml = None

FIXTURE = os.path.join(_X7, "fixtures", "research_today_vc")
LEGS_PROGRAM = os.path.join(_X7, "x7_legs.json")
TOLERANCE_MM = 0.2
LISTENERS = (os.path.join(_X7, "x7_record.py"), os.path.join(_BENCH, "omx", "record_teleop_pair.py"),
             os.path.join(_BENCH, "lib", "ros_capture.py"))
FORBIDDEN_CALLS = {"create_publisher", "publish", "create_client", "create_service", "call", "call_async",
                   "create_action_client"}


def need(test, module, name):
    """CI's native-tests installs numpy and pyyaml; without one a workstation skips and GitHub Actions fails
    (the rule of hostbuild.need_compiler, review CI-20)."""
    if module is not None:
        return
    if os.environ.get("GITHUB_ACTIONS"):
        test.fail(f"{name} is missing: X7's analyzer is not checked")
    test.skipTest(f"{name} is not installed here")


def _analyzer():
    import x7_analyze  # noqa: PLC0415 - numpy and the server package
    return x7_analyze


def _program():
    with open(LEGS_PROGRAM, encoding="utf-8") as fh:
        return json.load(fh)


def _expected():
    with open(os.path.join(FIXTURE, "expected.json"), encoding="utf-8") as fh:
        return json.load(fh)["legs"]


class AnalyzerReproducesTheResearch(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if np is None:
            return
        A = _analyzer()
        cls.A = A
        cls.poses = A.named_poses(_program())
        cls.recordings = [A.load_recording(os.path.join(FIXTURE, f"tempo{t}")) for t in (1, 2)]
        cls.legs, cls.failures = A.analyse(cls.recordings, cls.poses)

    def setUp(self):
        need(self, np, "numpy")

    def test_the_leg_split_is_exact(self):
        expected = _expected()
        self.assertEqual(len(self.legs), len(expected))
        self.assertEqual(sum(e["research"] for e in expected), 32, "the research's 16 legs at tempo 1 and 2")
        for got, want in zip(self.legs, expected):
            with self.subTest(leg=got["leg"], name=want["name"], tempo=want["tempo"]):
                self.assertEqual(got["tempo"], want["tempo"])
                self.assertLess(max(abs(a - b) for a, b in zip(got["q0"] + got["q1"], want["q0"] + want["q1"])), 1e-6)
                self.assertAlmostEqual(got["duration_s"], want["duration_s"], delta=1e-6)
                self.assertEqual(got["claw"], [want["claw"], want["claw"]])
                self.assertNotIn("?", got["name"], "every endpoint is HOME, OBS or a Position of the program")

    def test_d_min_and_sweep_within_0_2_mm(self):
        for got, want in zip(self.legs, _expected()):
            with self.subTest(name=want["name"], tempo=want["tempo"]):
                self.assertTrue(got["judged"])
                self.assertAlmostEqual(got["d_min_mm"], want["d_min_mm"], delta=TOLERANCE_MM)
                self.assertAlmostEqual(got["sweep_mm"], want["sweep_mm"], delta=TOLERANCE_MM)
                self.assertAlmostEqual(got["cmd_margin_mm"], want["cmd_margin_mm"], delta=1e-6)
                self.assertAlmostEqual(got["cal_cmd_margin_mm"], want["cal_cmd_margin_mm"], delta=1e-6)

    def test_the_interpolation_bound_is_reported(self):
        for got in self.legs:
            self.assertGreater(got["interpolation_bound_mrad"], 0.0)
            self.assertLess(got["interpolation_bound_mrad"], 5.0)
            self.assertAlmostEqual(got["max_gap_s"], 0.02, delta=1e-6)

    def test_the_predicted_verdict_tempo_1_passes_tempo_2_fails(self):
        tempo1 = [f for f in self.failures if f.startswith("tempo1")]
        tempo2 = [f for f in self.failures if f.startswith("tempo2")]
        self.assertEqual(tempo1, [])
        self.assertTrue(any("OBS->X7 r340 azm30" in f for f in tempo2), tempo2)


class TheBarFollowsTheContract(unittest.TestCase):
    """MD14's sweep bar is defined as the V1's calibrated residual; 2.41.14 raised that residual 13.0 -> 14.5 mm
    (verify report 2.41.14 m6, owner's coordinator decision 2026-12-21), so the bar is read from the contract and is
    14.5 mm today. A residual change moves the bar with it and fails the pin below, on purpose."""

    def setUp(self):
        need(self, np, "numpy")

    def test_the_sweep_bar_is_the_v1_calibrated_residual(self):
        A = _analyzer()
        self.assertEqual(A.BAR_SWEEP_MM, round(A.SF.TOWER_RESIDUAL_SERVER_M["v1"] * 1000.0, 6))
        self.assertEqual(A.BAR_SWEEP_MM, 14.5)
        self.assertEqual(A.BAR_D_MIN_MM, -1.0)


class AHoldIsNoLeg(unittest.TestCase):
    """A single-point hold at a measured pose between two legs (the driver's re-lock hold) is listed as a leg
    with no arm travel, never judged and never a failure; the legs around it keep their names."""

    def setUp(self):
        need(self, np, "numpy")

    def test_a_hold_between_legs(self):
        A = _analyzer()
        rec = A.load_recording(os.path.join(FIXTURE, "tempo2"))
        first = A.split_legs(rec.messages)
        k = rec.messages.index(first[1].messages[0])
        before = rec.messages[k - 1]
        q = before.points[-1][0].copy()
        q[:A.ARM] += 2e-4                                   # a few ticks off the commanded end
        rec.messages.insert(k, A.Message(first[1].start_s - 0.2, [(q, 0.0)]))
        legs = A.split_legs(rec.messages)
        self.assertEqual(len(legs), len(first) + 1)
        rec.messages = [m for leg in legs[:4] for m in leg.messages]     # the first legs only: keep it quick
        got, failures = A.analyse([rec], A.named_poses(_program()))
        self.assertEqual(failures, [])
        self.assertEqual(got[1]["judged"], False)
        self.assertEqual(got[1]["reason"], "no arm travel")
        self.assertTrue(got[0]["judged"] and got[2]["judged"])


def synthetic(legs, rest_s=1.0, delay_s=0.0, claw_between=None):
    """A recording of ``legs`` (``[(q0, q1, duration_s)]``, five arm joints each) as the server publishes them —
    ``build_segment``'s 30 Hz points in 30-point chunks re-based to their own start, each chunk arriving
    ``delay_s`` after the previous one's span, ``rest_s`` of quiet between legs (with ``claw_between``, a
    0.5 s claw message in that gap) — with encoders that follow the commanded path exactly, the driver's way, at
    50 Hz."""
    A = _analyzer()
    from physical_ai_server.workflow.trajectory_builder import build_segment  # noqa: PLC0415
    interpolate = A.driver_ast.load_driver(A.driver_ast.load_bus())["interpolate_trajectory"]
    claw = 0.9
    msgs, t = [], 1.0
    for n, (q0, q1, duration_s) in enumerate(legs):
        if n and claw_between is not None:
            pts = build_segment(list(q0) + [claw], list(q0) + [claw_between], 0.5)
            msgs.append(A.Message(t, [(np.array(q), tf) for q, tf in pts]))
            t += pts[-1][1]
            claw = claw_between
        points = build_segment(list(q0) + [claw], list(q1) + [claw], duration_s)
        start, chunk = 0.0, []
        for q, tf in points:
            chunk.append((np.array(q), tf - start))
            if len(chunk) == 30 or (q, tf) == points[-1]:
                msgs.append(A.Message(t, chunk))
                t += chunk[-1][1] + delay_s
                start, chunk = tf, []
        t += rest_s
    times = np.arange(0.5, t + 1.0, 0.02)
    arrivals = [m.arrival_s for m in msgs]
    joints = []
    for tt in times:
        k = int(np.searchsorted(arrivals, tt, side="right")) - 1
        if k < 0:
            joints.append(np.array(list(legs[0][0]) + [0.9]))
            continue
        m = msgs[k]
        joints.append(np.array(interpolate([(list(q), tf) for q, tf in m.points], tt - m.arrival_s)))
    return A.Recording("synthetic", {"tempo": 2.0}, msgs, times, np.array(joints), {})


HOME = [0.0, 0.64, 0.64, 0.0, 0.0]
OBS = [0.0, 0.10, 2.20, -1.61, 0.0]
MID = [h + 0.5 * (o - h) for h, o in zip(HOME, OBS)]
HOVER = [-1.309, 0.9381, 0.9944, -1.6271, 0.0]     # the research's OBS → hover r 0.156 m, azimuth +75°


class TheLegSplit(unittest.TestCase):
    def setUp(self):
        need(self, np, "numpy")

    def split(self, rec):
        return [(round(float(np.max(np.abs(leg.q0 - np.array(HOME)))), 3), len(leg.messages))
                for leg in _analyzer().split_legs(rec.messages)]

    def test_late_chunks_stay_one_leg(self):
        rec = synthetic([(HOME, OBS, 2.5), (OBS, HOME, 3.0)], delay_s=0.04)
        legs = _analyzer().split_legs(rec.messages)
        self.assertEqual([len(leg.messages) for leg in legs], [3, 3])

    def test_collinear_legs_with_a_rest_between_are_two(self):
        rec = synthetic([(HOME, MID, 1.25), (MID, OBS, 1.25)], rest_s=0.5)
        legs = _analyzer().split_legs(rec.messages)
        self.assertEqual(len(legs), 2)
        self.assertLess(float(np.max(np.abs(legs[0].q1 - np.array(MID)))), 1e-9)

    def test_a_claw_change_between_collinear_legs_splits_them(self):
        rec = synthetic([(HOME, MID, 1.25), (MID, OBS, 1.25)], rest_s=0.0, claw_between=0.05)
        legs = _analyzer().split_legs(rec.messages)
        self.assertEqual(len(legs), 2)
        self.assertEqual([leg.claw for leg in legs], [(0.9, 0.9), (0.05, 0.05)])

    def test_back_to_back_collinear_blocks_are_one_straight_leg(self):
        """With no quiet between them two collinear blocks are one straight joint-space line, and judging the
        line as one leg judges both (the margins and the sweep of a line are those of its parts)."""
        rec = synthetic([(HOME, MID, 1.25), (MID, OBS, 1.25)], rest_s=0.0)
        self.assertEqual(len(_analyzer().split_legs(rec.messages)), 1)


class EachLegItsOwnWindow(unittest.TestCase):
    """A leg's executed window ends where the next leg begins, even inside the 1.2 s settle."""

    def setUp(self):
        need(self, np, "numpy")

    def test_a_short_rest_does_not_mix_the_next_leg_in(self):
        """0.3 s of rest between HOME → OBS and OBS → a hover: the hover leg leaves OBS in another direction, so
        any of it inside the first leg's window would stand far off the first leg's line."""
        A = _analyzer()
        rec = synthetic([(HOME, OBS, 1.25), (OBS, HOVER, 1.25)], rest_s=0.3)
        got, failures = A.analyse([rec], {"HOME": np.array(HOME), "OBS": np.array(OBS), "HOVER": np.array(HOVER)})
        self.assertEqual([row["name"] for row in got], ["HOME->OBS", "OBS->HOVER"])
        self.assertEqual(failures, [])
        for row in got:
            with self.subTest(leg=row["name"]):
                self.assertLessEqual(row["sweep_mm"], 0.5 + 1e-6)
                self.assertAlmostEqual(row["d_min_1ms_mm"], 0.0, delta=TOLERANCE_MM)


class TheBar(unittest.TestCase):
    """The bar is judged on the closer of the two ``d_min`` measures (the research's 10 ms one and the 1 ms
    refined one) and on ``sweep``."""

    def setUp(self):
        need(self, np, "numpy")

    def test_cases(self):
        judge = _analyzer().judge_leg
        # the sweep bar is the V1's calibrated residual, 14.5 mm since 2.41.14 (TheBarFollowsTheContract)
        for d_min, d_min_1ms, sweep, ok in ((-0.5, -0.6, 14.4, True), (-1.2, -0.5, 1.0, False),
                                            (-0.5, -1.2, 1.0, False), (-0.5, -0.5, 14.6, False),
                                            (-1.0, -1.0, 14.5, True), (-0.5, -0.5, 13.1, True)):
            with self.subTest(d_min=d_min, d_min_1ms=d_min_1ms, sweep=sweep):
                row = {"d_min_mm": d_min, "d_min_1ms_mm": d_min_1ms, "sweep_mm": sweep}
                self.assertEqual(judge(row) is None, ok, judge(row))


class ExecutedEqualToCommanded(unittest.TestCase):
    """Encoders that follow the commanded path exactly give ``d_min`` 0 and ``sweep`` 0 — to the measure's own
    resolution. ``sweep``: an executed sample between two of the 1 mm line's samples stands up to half a step off
    them. ``d_min``: the research's 10 ms grid can step over the binding point of a fast leg, so it never reads
    below 0 and may read above it (up to 0.7 mm on these tempo-2 legs); refined to 1 ms it is 0."""

    def setUp(self):
        need(self, np, "numpy")

    def test_zero_within_the_line_step(self):
        A = _analyzer()
        rec = A.load_recording(os.path.join(FIXTURE, "tempo2"))
        interpolate = A.driver_ast.load_driver(A.driver_ast.load_bus())["interpolate_trajectory"]
        legs = A.split_legs(rec.messages)
        times, joints = [], []
        for leg in legs:
            t = np.arange(leg.start_s, leg.cmd_end_s + A.SETTLE_S, 0.02)
            q = A.commanded(leg, t, interpolate)
            joints.append(np.hstack([q, np.full((len(q), 1), leg.claw[0])]))
            times.append(t)
        rec.t_enc, rec.q_enc = np.concatenate(times), np.concatenate(joints)
        got, failures = A.analyse([rec], A.named_poses(_program()))
        self.assertEqual(failures, [])
        for row in got:
            with self.subTest(leg=row["leg"], name=row["name"]):
                self.assertGreaterEqual(row["d_min_mm"], -TOLERANCE_MM)
                self.assertLessEqual(row["d_min_mm"], 0.7)
                self.assertAlmostEqual(row["d_min_1ms_mm"], 0.0, delta=TOLERANCE_MM)
                self.assertLessEqual(row["sweep_mm"], 0.5 + 1e-6)


class TheRecord(unittest.TestCase):
    def setUp(self):
        need(self, np, "numpy")

    def test_main_writes_a_valid_x7_record(self):
        A = _analyzer()
        from lib import record  # noqa: PLC0415
        tmp = tempfile.mkdtemp(prefix="x7_")
        self.addCleanup(shutil.rmtree, tmp, True)
        with redirect_stdout(io.StringIO()):
            code = A.main([os.path.join(FIXTURE, "tempo1"), "--calibration", "arm_check", "--records-dir", tmp,
                           "--arm-serial", "V1-TEST"])
        self.assertEqual(code, 0, "tempo 1 passes")
        (record_id,) = os.listdir(tmp)
        folder = os.path.join(tmp, record_id)
        self.assertEqual(record.verify_record_folder(folder), [])
        with open(os.path.join(folder, "record.json"), encoding="utf-8") as fh:
            doc = json.load(fh)
        self.assertEqual((doc["gate"], doc["verdict_by_script"]), ("X7", "pass"))
        self.assertEqual(doc["proposed_bar"], {"d_min_mm_min": -1.0, "sweep_mm_max": 14.5,
                                               "d_min_judged_on": "min(d_min, d_min_1ms)"})
        self.assertEqual(doc["parameters"]["fixture_guard_sha256"],
                         record.sha256_file(reference_paths.abspath(reference_paths.FIXTURE_GUARD)))
        self.assertEqual(sorted(f["path"] for f in doc["raw_files"]),
                         ["raw/legs.csv.gz", "raw/tempo1_joint_states.csv.gz", "raw/tempo1_rail.csv.gz"])


class TheProgram(unittest.TestCase):
    """``x7_legs.json`` is a Roboter-Studio program the product runs: every block type is one the server
    dispatches (``tutorials-validate``'s rule), every Position is a V1 pose at the research's hover target."""

    def test_every_block_type_is_dispatched(self):
        need(self, yaml, "pyyaml")
        need(self, np, "numpy")
        parent = reference_paths.abspath(reference_paths.SERVER_PACKAGE_PARENT)
        if parent not in sys.path:
            sys.path.insert(0, parent)
        from physical_ai_server.workflow import handlers, interpreter  # noqa: PLC0415
        allowed = (set(handlers.STATEMENT_HANDLERS) | set(handlers.VALUE_EVALUATORS)
                   | set(interpreter.HAT_BLOCK_TYPES) | _tutorials_validate_builtins())
        used = set()

        def walk(block):
            used.add(block["type"])
            for value in (block.get("inputs") or {}).values():
                walk(value["block"])
            if "next" in block:
                walk(block["next"]["block"])

        for top in _program()["blocks"]["blocks"]:
            walk(top)
        self.assertEqual(used - allowed, set())
        self.assertIn("edubotics_while_visible", used, "the observation-pose leg comes only from it")

    def test_the_positions_are_the_research_hovers(self):
        need(self, np, "numpy")
        A = _analyzer()
        solver = A.v1_ik.V1IKSolver()
        z_tip = A.SF.MAT_THICKNESS_M + 0.075
        names = re.compile(r"^X7 r(\d{3}) az(m?)(\d+)$")
        driver = A.driver_ast.load_driver(A.driver_ast.load_bus())
        entries = _program()["edubotics-destinations"]["entries"]
        refs = set()

        def walk(block):
            if block["type"] == "edubotics_destination_ref":
                refs.add(block["fields"]["NAME"])
            for value in (block.get("inputs") or {}).values():
                walk(value["block"])
            if "next" in block:
                walk(block["next"]["block"])

        walk(_program()["blocks"]["blocks"][0])
        self.assertEqual(refs, {e["name"] for e in entries})
        for entry in entries:
            with self.subTest(position=entry["name"]):
                self.assertRegex(entry["name"], r"^[A-Za-zÄÖÜäöüß0-9 _-]{1,24}$")
                self.assertEqual((entry["kind"], entry["robot_type"]), ("pose", "v1_studio"))
                self.assertEqual(tuple(entry["joint_names"]), tuple(driver["JOINT_NAMES"]))
                r_mm, minus, az = names.match(entry["name"]).groups()
                r, az = int(r_mm) / 1000, -int(az) if minus else int(az)
                x, y = r * math.cos(math.radians(az)), r * math.sin(math.radians(az))
                q = solver.solve((x, y, z_tip - A.SF.LIFT_M), roll=0.0)
                self.assertEqual(entry["joints"][:5], [round(v, 4) for v in q])
                self.assertEqual((entry["x"], entry["y"], entry["z"]), (round(x, 4), round(y, 4), round(z_tip, 4)))

    def test_it_covers_the_research_targets(self):
        need(self, np, "numpy")
        A = _analyzer()
        poses = A.named_poses(_program())
        for want in _expected():
            if want["research"]:
                with self.subTest(name=want["name"]):
                    self.assertNotEqual(A.label(np.array(want["q1"]), poses), "?")
                    self.assertNotEqual(A.label(np.array(want["q0"]), poses), "?")


def _tutorials_validate_builtins():
    """The Blockly built-ins ``ci.yml``'s tutorials-validate job allows: its ``allowed |= {…}`` set literal."""
    with open(os.path.join(_REPO, ".github", "workflows", "ci.yml"), encoding="utf-8") as fh:
        ci = yaml.safe_load(fh)
    steps = ci["jobs"]["tutorials-validate"]["steps"]
    script = next(s["run"] for s in steps if "run" in s and "allowed |=" in s["run"])
    body = "\n".join(line for line in script.splitlines()[1:] if line.strip() != "PY")
    for node in ast.walk(ast.parse(body)):
        if isinstance(node, ast.AugAssign) and isinstance(node.value, ast.Set):
            return {elt.value for elt in node.value.elts}
    raise AssertionError("tutorials-validate's built-in set was not found")


class TheRecordersOnlyListen(unittest.TestCase):
    def test_no_publish_service_or_client(self):
        for path in LISTENERS:
            with self.subTest(path=os.path.relpath(path, _REPO)):
                with open(path, encoding="utf-8") as fh:
                    tree = ast.parse(fh.read())
                calls = {n.func.attr if isinstance(n.func, ast.Attribute) else getattr(n.func, "id", None)
                         for n in ast.walk(tree) if isinstance(n, ast.Call)}
                self.assertEqual(calls & FORBIDDEN_CALLS, set())

    def test_x7_record_names_the_drivers_joints(self):
        need(self, np, "numpy")
        import x7_record  # noqa: PLC0415
        A = _analyzer()
        driver = A.driver_ast.load_driver(A.driver_ast.load_bus())
        self.assertEqual(x7_record.JOINT_NAMES, tuple(driver["JOINT_NAMES"]))
        self.assertEqual(A.JOINT_NAMES, tuple(driver["JOINT_NAMES"]))


if __name__ == "__main__":
    unittest.main()
