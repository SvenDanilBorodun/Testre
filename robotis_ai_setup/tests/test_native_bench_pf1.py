# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Bench PF-1, the V1's quasi-static pinch force (``native/bench/pf1_pinch_force.py``), on B06's simulated V1 and
the simulator's clock: the points judged before anything is sent, the close into a simulated gauge and why it stops
pushing (the press load or current, the stall, the limit, the time, missed readings), the stop rules that end all
motion, the end by where the arm is, and the record written before anything ends the session. The forces are
measured at the bench; here the procedure, its safety and its arithmetic are.
"""

from __future__ import annotations

import argparse
import ast
import contextlib
import csv
import gzip
import io
import json
import os
import random
import shutil
import signal
import sys
import tempfile
import types
import unittest
from unittest import mock

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_BENCH = os.path.join(_REPO, "native", "bench")
for _p in (_BENCH, os.path.join(_REPO, "native", "devboard"), os.path.join(_REPO, "native", "protocol")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import pf1_pinch_force as pf1  # noqa: E402
import reference_paths  # noqa: E402
import rg_h1_hold_home as rg  # noqa: E402
from edubotics_devboard import arm_cases  # noqa: E402
from edubotics_devboard import feetech_sim as fs  # noqa: E402
from lib import bench_arm, bench_bus, driver_ast, record  # noqa: E402

SIX = (1, 2, 3, 4, 5, 6)
STARTED = "2026-12-21T09:00:00Z"
GOAL_BLOCK = bytes([41, 7])          # a SYNC_WRITE of the driver's goal block (Acceleration .. Goal_Speed)


def _args(tmp, point, **extra):
    base = dict(port="sim", arm_serial="V1-SIM", supply="sim", pc_model="sim", os_build="sim", cpu="sim",
                ram_gb=0, power="unknown", notes="", records_dir=tmp, point=point, repeats=1, gauge="sim gauge")
    base.update(extra)
    return argparse.Namespace(**base)


class Gauge:
    """A gauge fixed in the gap, in the simulator's 1 ms servo loop: the joint stops at ``contact`` (a tick) when it
    moves in ``direction``, and its output changes by ``per_tick`` per mille for each tick its goal leads past the
    contact (its position loop pressing on a hard stop), from what gravity had it hold. Taken off with ``remove``."""

    def __init__(self, sim, sid, direction, contact, per_tick):
        self.servo, self.direction, self.contact, self.per_tick = sim.servo(sid), direction, contact, per_tick
        self._real = self.servo.step
        self.servo.step = self._step

    def _step(self, dt=fs.SIM_TICK_US / 1e6):
        moved = self._real(dt)
        s, direction = self.servo, self.direction
        past = direction * (s.reading() - self.contact)
        if past > 0:
            s.p -= direction * past
            if direction * s.w > 0:
                s.w = 0.0
        lead = direction * (s.target() - self.contact)
        s.external = -direction * self.per_tick * max(0, lead)
        return moved

    def remove(self):
        self.servo.step = self._real
        self.servo.external = 0.0


def start_ticks(point):
    """The point's start pose in ticks (sign +1 on every joint)."""
    return tuple(2048 + int(round(q / fs.TICK_RAD)) for q in point.start)


class _Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="bench_pf1_")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.clock = fs.SimClock()

    def bench(self, sim, tower_kit=True):
        """A bench arm as a test builds it: leaving it switches the torque off unless ``run`` keeps it (``main``
        builds it keeping the torque from the start; ``test_main_asks_through_the_one_keyboard_reader…``)."""
        bus = bench_bus.open_bus("sim", fb=driver_ast.load_bus(self.clock.time_module()),
                                 serial_factory=sim.serial_factory())
        return bench_arm.BenchArm(bus, time_module=self.clock.time_module(), say=lambda _t: None, tower_kit=tower_kit)


def _half_margin_per_tick(point):
    """The stiffest servo the press lines are sized for: one goal tick raises its output by half the gap between the
    press line and the stop line (``PRESS_FRACTION`` and ``rg.STOP_LOAD_FRACTION`` of its overload threshold:
    Overload_Torque 80 % of Max_Torque_Limit, the claw's 150, the arm's 800)."""
    threshold = 0.8 * (150 if point.joint == 6 else 800)
    return 0.5 * (rg.STOP_LOAD_FRACTION - pf1.PRESS_FRACTION) * threshold


class PF1Session:
    """One PF-1 session on a simulated V1 that lies at HOME, with the tower kit; every step logged in order:
    ``("glide_home", ok)``, ``("glide_to", target)``, ``("halt", packets so far)``, ``("ask", prompt, torqued,
    packets so far, records written)``, ``("torque_off",)``. ``gauge_at`` puts a ``Gauge`` that many ticks into the
    close from the start (None: no gauge) with ``per_tick`` (default: half the margin, ``_half_margin_per_tick``);
    the operator takes it out at ``HOME_PROMPT``. ``events`` maps the n-th read of a servo's feedback to
    ``f(session)``, which runs before that read; ``fail_left`` fails that many of the pressing servo's next feedback
    reads (a missed reply). Answers: by the prompt's first words (``by_prompt``, each taken once), else ``default``; an
    exception class is raised, a function is called with the session. ``leave()`` is ``main``'s ``with`` block
    ending."""

    def __init__(self, case, name, *, gauge_at=40, per_tick=None, repeats=1, by_prompt=None, default="",
                 events=None, end_refused=False, out=None):
        self.case, self.point = case, pf1.POINTS[name]
        case.clock = fs.SimClock()
        self.sim = fs.v1_arm(state="provisioned", present=arm_cases.HOME_TICKS, clock=case.clock)
        self.arm = case.bench(self.sim)
        self.records = tempfile.mkdtemp(prefix="bench_pf1_rec_")
        case.addCleanup(shutil.rmtree, self.records, True)
        self.args = _args(self.records, name, repeats=repeats)
        self.sid = self.arm.driver["SERVO_IDS"][self.point.joint - 1]
        self.gauge = None
        if gauge_at is not None:
            contact = start_ticks(self.point)[self.point.joint - 1] + self.point.direction * gauge_at
            self.gauge = Gauge(self.sim, self.sid, self.point.direction, contact,
                               _half_margin_per_tick(self.point) if per_tick is None else per_tick)
        self.by_prompt, self.default = {"Done:": self.take_the_gauge_out, **(by_prompt or {})}, default
        self.events, self.feedbacks, self.fail_left = dict(events or {}), 0, 0
        self.log, self.out, self.err, self.verdict = [], "", "", None
        self.live_out = out
        arm = self.arm
        real_home, real_to, real_off, real_feedback = arm.glide_home, arm.glide_to, arm.torque_off, arm.feedback
        real_halt = arm.halt

        def glide_home(on_tick=None):
            if end_refused and self.of("glide_to"):
                glide = bench_arm.Glide(False, arm.driver["TOWER_GLIDE_REFUSAL_DE"], tuple(arm.read_positions()),
                                        None, ("refused", -0.01, "column"))
            else:
                glide = real_home(on_tick)
            self.log.append(("glide_home", glide.ok))
            return glide

        def glide_to(target, duration_s, on_tick=None):
            self.log.append(("glide_to", tuple(round(v, 4) for v in target), len(self.sim.write_log)))
            return real_to(target, duration_s, on_tick)

        def torque_off():
            self.log.append(("torque_off",))
            return real_off()

        def feedback(sid):
            self.feedbacks += 1
            action = self.events.get(self.feedbacks)
            if action is not None:
                action(self)
            if sid == self.sid and self.fail_left:
                self.fail_left -= 1
                return bench_bus.Health(sid, False)
            return real_feedback(sid)

        def halt():
            self.log.append(("halt", len(self.sim.packets)))
            return real_halt()

        arm.glide_home, arm.glide_to, arm.torque_off, arm.feedback = glide_home, glide_to, torque_off, feedback
        arm.halt = halt

    def ask(self, prompt):
        written = len([f for f in os.listdir(self.records) if f.startswith("PF-1-")])
        self.log.append(("ask", prompt, bool(self.arm.node._torque_on), len(self.sim.packets), written))
        keys = [key for key in self.by_prompt if prompt.startswith(key)]
        answer = self.by_prompt.pop(keys[0]) if keys else self.default
        if isinstance(answer, type) and issubclass(answer, BaseException):
            raise answer
        return answer(self) if callable(answer) else answer

    def take_the_gauge_out(self, _session=None):
        if self.gauge is not None:
            self.gauge.remove()
        return ""

    def run(self):
        stdout = io.StringIO()
        try:
            with contextlib.redirect_stdout(stdout):
                self.verdict = pf1.run(self.arm, self.args, STARTED, ask=self.ask, out=self.live_out)
        finally:
            self.out = stdout.getvalue()
        return self.verdict

    def leave(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.arm.close()
        self.err += err.getvalue()

    def of(self, kind):
        return [entry[1:] for entry in self.log if entry[0] == kind]

    def prompts(self):
        return [entry[0] for entry in self.of("ask")]

    def record(self):
        folders = [os.path.join(self.records, f) for f in sorted(os.listdir(self.records)) if f.startswith("PF-1-")]
        self.case.assertEqual(len(folders), 1, os.listdir(self.records))
        self.case.assertEqual(record.verify_record_folder(folders[0]), [])
        with open(os.path.join(folders[0], "record.json"), encoding="utf-8") as fh:
            doc = json.load(fh)
        doc["_raw"] = {}
        for name in ("press", "stop_rules"):
            path = os.path.join(folders[0], "raw", f"{name}.csv.gz")
            with gzip.open(path, "rt", encoding="utf-8", newline="") as fh:
                doc["_raw"][name] = list(csv.DictReader(fh))
        return doc

    def goal_writes(self, after=0):
        """The SYNC_WRITEs of the driver's goal block among the packets from ``after`` on."""
        return [p for p in self.sim.packets[after:] if p.instr == fs.SYNC_WRITE and p.params[:2] == GOAL_BLOCK]

    def torque_off_writes(self):
        return [w for w in self.sim.write_log if w.addr <= 40 < w.addr + len(w.data) and w.data[40 - w.addr] == 0]

    def written_goals(self, start=0, end=None):
        """Every goal tick written to the pressing servo among the writes ``start:end``, in order."""
        return [w.data[1] | w.data[2] << 8 for w in self.sim.write_log[start:end]
                if w.sid == self.sid and w.addr == 41 and len(w.data) == 7]


def _rows(doc, sid, phase=None):
    return [r for r in doc["_raw"]["press"] if r["sid"] == str(sid) and r["ok"] == "1"
            and (phase is None or r["phase"] == phase)]


# ── the points, judged before anything is sent ──────────────────────────────────
class ThePoints(_Case):
    def setUp(self):
        super().setUp()
        sim = fs.v1_arm(state="provisioned", present=arm_cases.HOME_TICKS, clock=self.clock)
        self.arm = self.bench(sim)
        self.flat = self.bench(fs.v1_arm(state="provisioned", present=arm_cases.HOME_TICKS, clock=self.clock),
                               tower_kit=False)

    def test_the_three_points(self):
        """The claw closes on its own close command (``_FIXED_CATALOG_V1``'s 0.05) from HOME with the claw open, the
        elbow folds the level forearm down in front of the upright upper arm, the shoulder leans the upper arm forward
        toward the base; only the closing joint moves, every other one holds its start value."""
        self.assertEqual(sorted(pf1.POINTS), ["claw", "elbow", "shoulder"])
        claw, elbow, shoulder = (pf1.POINTS[n] for n in ("claw", "elbow", "shoulder"))
        self.assertEqual((claw.joint, claw.direction, claw.start, claw.limit),
                         (6, -1, bench_arm.HOME_ARM_RAD + (bench_arm.CLAW_OPEN_RAD,), 0.05))
        self.assertEqual((elbow.joint, elbow.direction), (3, -1))
        self.assertEqual((shoulder.joint, shoulder.direction), (2, 1))
        d = self.arm.driver
        for point in pf1.POINTS.values():
            with self.subTest(point=point.name):
                self.assertEqual(len(point.start), 6)
                self.assertEqual(point.start[5], d["GRIPPER_OPEN_RAD"], "the claw open as the activation leaves it")
                self.assertEqual(point.direction * (point.limit - point.start[point.joint - 1]) > 0, True,
                                 "the limit lies in the closing direction")
                for i, value in enumerate(point.start[:5] + (point.limit,)):
                    index = i if i < 5 else point.joint - 1
                    lo, hi = d["JOINT_LIMITS_RAD"][index]
                    self.assertTrue(lo <= value <= hi)
                    self.assertEqual(d["rad_to_command_tick"](value, 1), d["rad_to_tick"](value, 1))
                self.assertIn("never held by hand", point.setup)
                if 2 <= point.joint <= 4:
                    for value in (point.start[point.joint - 1], point.limit):
                        pose = list(point.start[:5])
                        pose[point.joint - 1] = value
                        gravity = rg.holding_torques(self.arm.geometry, pose)[point.joint - 2]
                        self.assertGreater(point.direction * gravity, 0.0,
                                           "gravity helps the close, so the press first unloads what the servo holds")

    def test_every_point_is_judged_clear(self):
        for arm in (self.arm, self.flat):
            for point in pf1.POINTS.values():
                with self.subTest(point=point.name, tower_kit=arm.tower_kit):
                    self.assertIsNone(pf1.point_refusal(arm, point))

    def test_the_points_in_the_servers_self_collision_model(self):
        """The server's box model (``workflow/arm_geometry.py``): every two non-adjacent links stay apart on the way
        from HOME to each start and over each close, the claw open (the closing claw's box is its whole band)."""
        parent = reference_paths.abspath(reference_paths.SERVER_PACKAGE_PARENT)
        if parent not in sys.path:
            sys.path.insert(0, parent)
        try:
            from physical_ai_server.workflow import arm_geometry, v1_ik  # noqa: PLC0415
        except ImportError as exc:      # numpy: CI's native-tests installs it
            if os.environ.get("GITHUB_ACTIONS"):
                self.fail(f"the server package does not import: {exc}")
            self.skipTest(str(exc))
        geometry = arm_geometry.ArmGeometry(v1_ik.V1IKSolver())
        home = list(bench_arm.HOME_ARM_RAD) + [bench_arm.CLAW_OPEN_RAD]
        for point in pf1.POINTS.values():
            limit = list(point.start)
            limit[point.joint - 1] = point.limit
            with self.subTest(point=point.name):
                self.assertGreaterEqual(geometry.swept_self_clearance(home, list(point.start)),
                                        rg.POSE_SELF_CLEARANCE_M)
                self.assertGreaterEqual(geometry.swept_self_clearance(list(point.start), limit),
                                        rg.POSE_SELF_CLEARANCE_M)

    def test_a_point_whose_way_or_close_is_unsafe_is_refused(self):
        elbow = pf1.POINTS["elbow"]
        cases = (
            ("the close into the table", pf1.Point("elbow", 3, -1, elbow.start, 0.4, elbow.setup), "into the table"),
            ("a limit outside the driver's limits", pf1.Point("elbow", 3, -1, elbow.start, -0.1, elbow.setup),
             "outside the driver's limits"),
            ("a limit in the goal edge margin", pf1.Point("shoulder", 2, 1, (0.0, 1.5708, 1.5708, 0.0, 0.0, 0.9), 3.05,
                                                          elbow.setup), "goal edge margin"),
            ("a start the tower check refuses", pf1.Point("shoulder", 2, 1, (0.0, 1.5708, 2.85, 1.0, 0.0, 0.9), 2.0,
                                                          elbow.setup), "tower check"),
            ("a limit behind the start", pf1.Point("elbow", 3, -1, elbow.start, 1.6, elbow.setup), "closing direction"),
            ("a close the tower check refuses", pf1.Point("shoulder", 2, -1, elbow.start, 0.3, elbow.setup),
             "tower check answers refused for the close"),
        )
        for what, point, words in cases:
            with self.subTest(what):
                refusal = pf1.point_refusal(self.arm, point)
                self.assertIsNotNone(refusal)
                self.assertIn(words, refusal)
        for what, point, _words in cases[3:6:2]:
            with self.subTest(what, tower_kit=False):
                self.assertIsNone(pf1.point_refusal(self.flat, point), "the tower check only with the tower kit")

    def test_the_pace(self):
        """The close is the server's quintic, its peak at ``CLOSE_PEAK_RAD_S``: one period's goal step is under one
        tick, so the push ends within one goal tick of its line."""
        d = self.arm.driver
        for point in pf1.POINTS.values():
            with self.subTest(point=point.name):
                travel = abs(point.limit - point.start[point.joint - 1])
                duration = pf1.close_duration(point)
                self.assertAlmostEqual(duration, bench_arm.QUINTIC_PEAK_VELOCITY_FACTOR * travel / pf1.CLOSE_PEAK_RAD_S)
                leg = bench_arm.quintic_leg([0.0], [travel], duration)
                self.assertAlmostEqual(leg[-1][1], duration)
                steps = [b[0][0] - a[0][0] for a, b in zip(leg, leg[1:])]
                dt = duration / len(leg)
                self.assertLessEqual(max(steps) / dt, pf1.CLOSE_PEAK_RAD_S * 1.0001)
        self.assertLess(pf1.CLOSE_PEAK_RAD_S / d["LOOP_HZ"], d["RAD_PER_TICK"])

    def test_the_hold_is_quasi_static(self):
        """The press is held at least twice as long as a contact needs to count as quasi-static (a clamping)."""
        self.assertEqual(pf1.QUASI_STATIC_S, 0.5)
        self.assertGreaterEqual(pf1.HOLD_S, 2 * pf1.QUASI_STATIC_S)

    def test_the_press_lines_lie_below_the_stop_lines(self):
        """60 % of the servo's own overload threshold and of the over-current trip; the stop rules sit at 90 %."""
        stop_ma = rg.stop_currents_ma()[2]
        load, current = pf1.press_lines(640.0, stop_ma)
        self.assertAlmostEqual(load, 384.0)
        self.assertAlmostEqual(current, 0.6 * 310 * 6.5)
        self.assertAlmostEqual(pf1.press_lines(120.0, stop_ma)[0], 72.0)
        self.assertLess(load, rg.STOP_LOAD_FRACTION * 640.0)
        self.assertLess(current, stop_ma)


# ── the close, the hold, the release, and the record ────────────────────────────
class ThePress(_Case):
    def test_a_press_at_each_point(self):
        """Each point on a gauge 40 ticks into the close, its servo as stiff as the press line's margin allows: the
        push ends at the press line (the servo's load changed by it since the close began, whatever gravity holds),
        never past the stop line; the servo holds its last goal for the hold; the arm releases to the start; the peak
        typed is recorded with the lever and the torque they give; the session ends at HOME with the question after
        the record, and only its answer lets the torque go off."""
        for name in ("claw", "elbow", "shoulder"):
            with self.subTest(point=name):
                session = PF1Session(self, name, by_prompt={"The lever": "50", "Repeat 1: the gauge": "41,5"})
                self.assertEqual(session.run(), "no_bar")
                limp = [e for e in session.of("ask") if e[0] == bench_arm.LIMP_AT_END]
                self.assertEqual(len(limp), 1)
                self.assertTrue(limp[0][1], "asked while the arm still holds")
                self.assertEqual(limp[0][3], 1, "after the record")
                session.leave()
                self.assertEqual([session.sim.torque(sid) for sid in SIX], [0] * 6, "the answer let it go off")
                doc = session.record()
                self.assertEqual((doc["gate"], doc["verdict_by_script"]), ("PF-1", "no_bar"))
                summary = doc["summary"]
                self.assertEqual((summary["point"], summary["servo"], summary["lever_mm"]), (name, session.sid, 50.0))
                (one,) = summary["repeats"]
                self.assertEqual(one["ended_by"], "load")
                line = doc["parameters"]["press_lines"]["load_change_permille"]
                self.assertGreaterEqual(abs(one["push"]["load_change_permille"]), line)
                self.assertLess(abs(one["push"]["load_change_permille"]), line + _half_margin_per_tick(session.point)
                                + 1, "within one goal tick of the line")
                stop = rg.STOP_LOAD_FRACTION * summary["overload_permille"][str(session.sid)]
                mine = _rows(doc, session.sid)
                self.assertTrue(mine)
                self.assertTrue(all(abs(int(r["load_permille"])) <= stop for r in mine), "never past the stop line")
                self.assertAlmostEqual(len(_rows(doc, session.sid, "hold")), pf1.HOLD_S * 50, delta=1)
                self.assertGreater(one["stall_evidence"]["lead_growth_rad"], 0.0, "it pressed on the gauge")
                self.assertEqual((one["gauge_n"], one["torque_nm"]), (41.5, round(41.5 * 0.050, 4)))
                self.assertTrue(one["released"])
                self.assertEqual(summary["stop_rules"]["crossings"], 0)
                self.assertIsNone(summary["left_energised"])
                kinds = [k for k, *_rest in session.log if k not in ("ask", "halt")]
                self.assertEqual(kinds, ["glide_home", "glide_to", "glide_to", "glide_to", "glide_home", "torque_off"])
                self.assertEqual(session.of("glide_to")[1][0][session.point.joint - 1], session.point.limit,
                                 "the close is a leg to the limit")

    def test_three_repeats(self):
        session = PF1Session(self, "claw", repeats=3, by_prompt={"Repeat 1: the gauge": "40", "Repeat 2: the gauge":
                                                                  "41", "Repeat 3: the gauge": "39.5"})
        session.run()
        session.leave()
        summary = session.record()["summary"]
        self.assertEqual([(r["repeat"], r["ended_by"]) for r in summary["repeats"]], [(1, "load"), (2, "load"),
                                                                                      (3, "load")])
        self.assertEqual(summary["gauge_n"], [40.0, 41.0, 39.5])
        self.assertEqual(len([p for p in session.prompts() if p.startswith("Repeat ") and "Enter to close" in p]), 3)
        self.assertEqual(pf1.parse_args(["--bench", "--port", "COM7", "--point", "claw"]).repeats, pf1.REPEATS)
        self.assertEqual(pf1.REPEATS, 3)

    def test_the_stall_ends_the_push_and_nothing_winds_up_past_it(self):
        """A servo too soft to reach its press line (2 per mille a tick): the push ends when its goal leads it by
        ``STALL_LEAD_RAD`` more than when the close began, and no goal written to it, in the push or the hold, leads
        the gauge by more than that and a tick."""
        session = PF1Session(self, "elbow", per_tick=2.0)
        session.run()
        session.leave()
        doc = session.record()
        (one,) = doc["summary"]["repeats"]
        self.assertEqual(one["ended_by"], "stall")
        evidence = one["stall_evidence"]
        self.assertGreaterEqual(evidence["lead_growth_rad"], pf1.STALL_LEAD_RAD)
        self.assertLess(abs(evidence["advance_rad"]), evidence["goal_advance_rad"],
                        "the joint stopped while its goal went on")
        contact, direction = session.gauge.contact, session.point.direction
        lead_ticks = pf1.STALL_LEAD_RAD / fs.TICK_RAD
        self.assertLessEqual(direction * (one["goal_held_tick"] - contact), lead_ticks + 1)
        (_start, _w0), (_close, close_mark), (_release, release_mark) = session.of("glide_to")
        goals = session.written_goals(close_mark, release_mark)
        self.assertTrue(goals)
        self.assertLessEqual(max(direction * (g - contact) for g in goals), lead_ticks + 1,
                             "no goal ever led the gauge further")

    def test_the_current_ends_the_push(self):
        """The claw's current line (60 % of its trip) before its load line: its stop current set to 90 mA here, so the
        line is 60 mA, about six ticks into the press on a servo whose output rises 4 per mille a tick."""
        stop = {**rg.stop_currents_ma(), 6: 90.0}
        with mock.patch.object(rg, "stop_currents_ma", lambda: dict(stop)):
            session = PF1Session(self, "claw", per_tick=4.0)
            session.run()
        session.leave()
        doc = session.record()
        (one,) = doc["summary"]["repeats"]
        self.assertEqual(one["ended_by"], "current")
        self.assertGreaterEqual(abs(one["push"]["current_ma"]), doc["parameters"]["press_lines"]["current_ma"])

    def test_without_a_gauge_the_close_ends_at_its_limit(self):
        session = PF1Session(self, "elbow", gauge_at=None)
        session.run()
        session.leave()
        (one,) = session.record()["summary"]["repeats"]
        self.assertEqual(one["ended_by"], "limit")
        self.assertAlmostEqual(one["push"]["position_rad"], pf1.POINTS["elbow"].limit, delta=0.03)
        self.assertIsNone(one["gauge_n"])

    def test_the_time_limit_ends_the_push(self):
        with mock.patch.object(pf1, "CLOSE_TIME_FACTOR", 0.05):
            session = PF1Session(self, "shoulder", gauge_at=None)
            session.run()
        session.leave()
        (one,) = session.record()["summary"]["repeats"]
        self.assertEqual(one["ended_by"], "time")

    def test_two_missed_readings_in_a_row_end_the_push_and_one_does_not(self):
        for drops, ended_by in ((1, "load"), (2, "unread")):
            with self.subTest(drops=drops):
                def miss(session, drops=drops):
                    session.fail_left = drops
                session = PF1Session(self, "claw", events={400: miss})
                session.run()
                session.leave()
                (one,) = session.record()["summary"]["repeats"]
                self.assertEqual(one["ended_by"], ended_by)


# ── the stop rules: nothing moves after one ─────────────────────────────────────
def _on_sim(action):
    """An event (``PF1Session.events``) that acts on the simulator."""
    return lambda session: action(session.sim)


class StopRules(_Case):
    def _stopped(self, session, rule, sid, peak=True):
        """``session`` ran into stop rule ``rule`` on servo ``sid``: the warning in capitals with the bell; the push
        halted there, and after it no goal is written and nothing is switched off — no release, no next repeat, no
        glide home, no question before a torque-off, not on the way out either; the operator asked for the peak with
        the 12 V off first (``peak``); the arm left energised, said in capitals; the record names the rule."""
        session.run()
        self.assertIn("\a!!! STOP RULE CROSSED", session.out)
        mark = session.of("halt")[-1][0]
        self.assertEqual(session.goal_writes(mark), [], "no goal written after the stop rule")
        self.assertEqual(session.torque_off_writes(), [])
        self.assertEqual(len(session.of("glide_to")), 2, "the way to the start and the close, nothing after")
        self.assertEqual(len(session.of("glide_home")), 1)
        self.assertNotIn(bench_arm.LIMP_AT_END, session.prompts())
        self.assertEqual(pf1.STOPPED_PEAK_PROMPT in session.prompts(), peak)
        session.leave()
        self.assertEqual(session.torque_off_writes(), [], "and the way out switches nothing off")
        self.assertEqual(session.goal_writes(mark), [])
        doc = session.record()
        rows = doc["_raw"]["stop_rules"]
        self.assertTrue(any(r["rule"] == rule and r["sid"] == str(sid) for r in rows), rows)
        self.assertEqual(doc["summary"]["stop_rules"]["crossings"], len(rows))
        self.assertIsNotNone(doc["summary"]["left_energised"])
        return doc

    def test_a_servo_stiffer_than_the_margin_crosses_the_load_line(self):
        """One goal tick on a servo whose output rises 200 per mille a tick takes the claw past its stop line: the
        stop rule fires before its press line is judged, and nothing moves after it."""
        session = PF1Session(self, "claw", per_tick=200.0, by_prompt={pf1.STOPPED_PEAK_PROMPT: "60"})
        doc = self._stopped(session, "load", 6)
        self.assertIn(rg.STOPPED_LEFT, session.out)
        (one,) = doc["summary"]["repeats"]
        self.assertEqual((one["ended_by"], one["gauge_n"]), ("stop_rule", 60.0))
        self.assertTrue(doc["summary"]["left_energised"].startswith("a stop rule crossed"))

    def test_each_stop_rule_in_the_close(self):
        cases = (
            ("temperature_c", 2, lambda sim: sim.set_temperature(2, 61)),
            ("flags", 3, lambda sim: sim.force_status_bits(3, 0x20)),
            ("status", 4, lambda sim: sim.force_status_bits(4, 0x02)),
            ("voltage_dv", 5, lambda sim: setattr(sim.servo(5), "voltage_dv", 100)),
            ("no_reading", 1, lambda sim: sim.set_silent(1)),
            ("current_ma", 2, lambda sim: sim.set_external_load(2, 700)),
            ("torque_off", 4, lambda sim: sim.brown_out([4])),
        )
        for rule, sid, event in cases:
            with self.subTest(rule=rule):
                session = PF1Session(self, "elbow", events={200: _on_sim(event)})
                self._stopped(session, rule, sid)

    def test_a_reset_in_the_hold(self):
        session = PF1Session(self, "elbow")
        real = session.arm.hold

        def hold(seconds, on_tick=None):
            session.events[session.feedbacks + 40] = _on_sim(lambda sim: sim.brown_out([4]))
            return real(seconds, on_tick)

        session.arm.hold = hold
        doc = self._stopped(session, "torque_off", 4)
        self.assertIsNotNone(doc["summary"]["reset"])
        self.assertIn("A SERVO RESET", session.out)
        self.assertEqual(doc["summary"]["repeats"][0]["ended_by"], "load", "the push had ended; the hold stopped")

    def test_a_reset_is_caught_in_the_period_it_happens(self):
        """Every servo's Torque_Enable is read every period before its goal write: servo 4 resets in a period whose
        round-robin reading is another servo's (and the next three are too), and no goal is written after it."""
        marks = {}

        def brown_out(session):
            marks["reset"] = len(session.sim.packets)
            session.sim.brown_out([4])
        session = PF1Session(self, "elbow", events={2 * 98 + 1: brown_out})    # period 98: the round robin reads 6
        self._stopped(session, "torque_off", 4)
        self.assertEqual(session.goal_writes(marks["reset"]), [])

    def test_a_reset_before_the_close_starts_nothing(self):
        session = PF1Session(self, "elbow", by_prompt={"Repeat 1 of 1": lambda s: s.sim.brown_out([4]) or ""})
        session.run()
        self.assertEqual(len(session.of("glide_to")), 1, "the close never started")
        mark = [e for e in session.of("ask") if e[0].startswith("Repeat 1 of 1")][0][2]
        self.assertEqual(session.goal_writes(mark), [])
        session.leave()
        self.assertEqual(session.torque_off_writes(), [])
        doc = session.record()
        self.assertIsNotNone(doc["summary"]["reset"])
        self.assertEqual(doc["summary"]["repeats"][0]["ended_by"], "reset")
        self.assertIn("A SERVO RESET", session.out)


# ── the end, by where the arm is; the record first ──────────────────────────────
class TheEnd(_Case):
    def _left(self, session, said=rg.LEFT_AWAY_FROM_HOME):
        session.leave()
        self.assertEqual(session.torque_off_writes(), [])
        self.assertEqual(session.of("torque_off"), [])
        self.assertIn(said, session.out)
        self.assertNotIn(bench_arm.LIMP_AT_END, session.prompts())
        self.assertIn(bench_arm.LEFT_ENERGISED, session.err)
        return session.record()

    def test_ctrl_c_in_the_press_leaves_the_arm_energised(self):
        """Mid-press the arm is away from HOME, the claw's too (its arm joints stand at HOME, its claw presses): "at
        HOME" is only what the driver's HOME glide and a fresh reading say."""
        def interrupt(_session):
            raise KeyboardInterrupt
        for name in ("elbow", "claw"):
            with self.subTest(point=name):
                session = PF1Session(self, name, events={300: interrupt})
                with self.assertRaises(KeyboardInterrupt):
                    session.run()
                doc = self._left(session)
                self.assertTrue(doc["summary"]["interrupted"])
                self.assertEqual(doc["summary"]["left_energised"], "Ctrl+C away from HOME")
                self.assertTrue(doc["_raw"]["press"], "the press so far is kept")

    def test_a_gauge_left_in_the_way_of_the_glide_home(self):
        """The operator leaves the gauge under the forearm at ``Done``: the forearm stops on it during the driver's
        HOME glide, a fresh reading does not put the arm at HOME (``ArmState.glide``), and it is left energised in
        capitals, never switched off."""
        session = PF1Session(self, "elbow", by_prompt={"Done:": ""})
        session.run()
        doc = self._left(session)
        self.assertEqual(doc["summary"]["end_glide"],
                         {"ok": False, "message": "stopped before its end: the arm does not read at its goal"})
        self.assertEqual(doc["summary"]["left_energised"], "the glide back to HOME was refused")

    def test_an_error_in_the_press_leaves_the_arm_energised(self):
        def defect(_session):
            raise RuntimeError("a defect")
        session = PF1Session(self, "shoulder", events={300: defect})
        with self.assertRaises(RuntimeError):
            session.run()
        doc = self._left(session)
        self.assertEqual(doc["summary"]["error"], "RuntimeError: a defect")

    def test_end_of_input_at_the_peak(self):
        session = PF1Session(self, "elbow", by_prompt={"Repeat 1: the gauge": EOFError})
        with self.assertRaises(EOFError):
            session.run()
        doc = self._left(session)
        self.assertTrue(doc["summary"]["left_energised"].startswith("error away from HOME: EOFError"))
        self.assertTrue(doc["summary"]["repeats"][0]["released"])

    def test_a_refused_glide_home_leaves_the_arm_energised(self):
        session = PF1Session(self, "elbow", end_refused=True)
        session.run()
        self.assertEqual(session.of("glide_home")[-1], (False,))
        self.assertEqual(session.prompts()[-1], rg.LEFT_PROMPT)
        doc = self._left(session)
        self.assertEqual(doc["summary"]["left_energised"], "the glide back to HOME was refused")

    def test_a_reset_after_the_glide_home_is_found_at_the_end(self):
        """The end reads every servo's Torque_Enable afresh before it asks (``ArmState.at_end``): servo 2 resets
        right after the arm reached HOME, and the arm is left to the 12 V switch, never asked about or switched off."""
        session = PF1Session(self, "claw")
        real, calls = session.arm.glide_home, []

        def glide_home(on_tick=None):
            glide = real(on_tick)
            calls.append(glide.ok)
            if len(calls) == 2 and glide.ok:
                session.sim.brown_out([2])
            return glide

        session.arm.glide_home = glide_home
        session.run()
        self.assertEqual(calls, [True, True])
        self.assertIn("A SERVO RESET", session.out)
        self.assertNotIn(bench_arm.LIMP_AT_END, session.prompts())
        session.leave()
        self.assertEqual(session.torque_off_writes(), [])
        self.assertTrue(session.record()["summary"]["left_energised"].startswith("servo reset"))

    def test_no_answer_at_home_leaves_the_arm_energised(self):
        session = PF1Session(self, "claw", by_prompt={bench_arm.LIMP_AT_END: EOFError})
        with self.assertRaises(EOFError):
            session.run()
        session.leave()
        self.assertEqual(session.torque_off_writes(), [])
        self.assertIsNone(session.record()["summary"]["left_energised"])

    def test_a_ctrl_c_while_the_record_is_written_is_held_until_it_is(self):
        self.addCleanup(signal.signal, signal.SIGINT, signal.getsignal(signal.SIGINT))
        signal.signal(signal.SIGINT, signal.default_int_handler)
        real = record.write_record

        def interrupted_write(*a, **kw):
            signal.raise_signal(signal.SIGINT)
            return real(*a, **kw)

        for name, kw in (("elbow", {"end_refused": True}), ("claw", {})):
            with self.subTest(point=name):
                session = PF1Session(self, name, **kw)
                with mock.patch.object(record, "write_record", interrupted_write), \
                        self.assertRaises(KeyboardInterrupt):
                    session.run()
                session.leave()
                session.record()
                self.assertEqual(bench_arm.LIMP_AT_END in session.prompts(), name == "claw")

    def test_a_defect_in_the_summary_keeps_the_record(self):
        session = PF1Session(self, "claw")
        with mock.patch.object(pf1.Press, "summary", side_effect=RuntimeError("a defect in the summary")), \
                self.assertRaises(RuntimeError):
            session.run()
        session.leave()
        doc = session.record()
        self.assertEqual(doc["summary"]["summary_error"], "RuntimeError: a defect in the summary")


# ── before anything is sent ─────────────────────────────────────────────────────
class BeforeAnythingIsSent(_Case):
    BASE = ["--bench", "--port", "COM7", "--point", "claw"]

    def test_the_arguments(self):
        args = pf1.parse_args(self.BASE + ["--repeats", "5", "--gauge", "HP-500, 500 N, 0.1 N"])
        self.assertEqual((args.point, args.repeats, args.gauge), ("claw", 5, "HP-500, 500 N, 0.1 N"))
        for argv in (["--repeats", "0"], ["--repeats", str(pf1.REPEATS_MAX + 1)], ["--point", "wrist"]):
            with self.subTest(argv=argv), self.assertRaises(SystemExit) as ctx, \
                    contextlib.redirect_stderr(io.StringIO()):
                pf1.parse_args(["--bench", "--port", "COM7", "--point", "claw"] + argv)
            self.assertEqual(ctx.exception.code, 2)

    def test_the_question_comes_before_any_packet_and_ctrl_c_there_sends_nothing(self):
        session = PF1Session(self, "claw", by_prompt={"Press Enter to go on": KeyboardInterrupt})
        with self.assertRaises(KeyboardInterrupt):
            session.run()
        first = session.of("ask")[0]
        self.assertTrue(first[0].startswith("Press Enter to go on"))
        self.assertEqual(session.sim.packets, [], "nothing was sent")
        self.assertEqual(os.listdir(session.records), [])

    def test_a_bad_rig_or_point_stops_before_anything_is_sent(self):
        session = PF1Session(self, "claw")
        session.args.arm_serial = " V1"
        with self.assertRaises(record.RecordRefused):
            session.run()
        self.assertEqual(session.sim.packets, [])
        session = PF1Session(self, "elbow")
        with mock.patch.dict(pf1.POINTS, {"elbow": pf1.Point("elbow", 3, -1, pf1.POINTS["elbow"].start, 0.4, "")}), \
                self.assertRaises(SystemExit) as ctx:
            session.run()
        self.assertIn("Nothing was sent to the arm", str(ctx.exception))
        self.assertEqual(session.sim.packets, [])

    def test_main_asks_through_the_one_keyboard_reader_and_keeps_the_torque(self):
        with open(os.path.join(_BENCH, "pf1_pinch_force.py"), encoding="utf-8") as fh:
            tree = ast.parse(fh.read())
        main = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "main")
        calls = [n for n in ast.walk(main) if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "run"]
        self.assertEqual(len(calls), 1)
        keywords = {k.arg: ast.dump(k.value) for k in calls[0].keywords}
        self.assertEqual(keywords.get("ask"), ast.dump(ast.Attribute(ast.Name("lines", ast.Load()), "ask",
                                                                   ast.Load())))
        sim = fs.v1_arm(state="provisioned", present=arm_cases.HOME_TICKS, clock=self.clock, torque=True)
        real_open, real_arm = bench_bus.open_bus, bench_arm.BenchArm
        with mock.patch.object(bench_bus, "open_bus",
                               lambda port: real_open("sim", fb=driver_ast.load_bus(self.clock.time_module()),
                                                      serial_factory=sim.serial_factory())), \
                mock.patch.object(bench_arm, "BenchArm",
                                  lambda bus, **kw: real_arm(bus, time_module=self.clock.time_module(), **kw)), \
                mock.patch.object(bench_arm, "protect", lambda arm: arm), \
                mock.patch.object(bench_arm, "OperatorLines", lambda: types.SimpleNamespace(ask=input)), \
                mock.patch.object(pf1, "run", side_effect=KeyboardInterrupt), \
                contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(pf1.main(self.BASE + ["--records-dir", self.tmp, "--arm-serial", "V1-SIM"]), 130)
        self.assertEqual(sim.write_log, [], "an arm an earlier run left energised is never switched off")

    def test_the_worst_case_record_fits_twice_under_the_cap(self):
        """``REPEATS_MAX`` repeats, each close running to its time limit, every field of the press table at its full
        range (a fixed seed): the raw tables stay at least twice under the record's 5 MiB cap."""
        rng = random.Random(1)
        longest = max(pf1.close_duration(p) for p in pf1.POINTS.values())
        periods = int((pf1.CLOSE_TIME_FACTOR * (longest + 1.0) + pf1.HOLD_S) * 50) + 1
        rows = [[k, "close", round(i / 50 + rng.random() * 1e-3, 3), sid, 1, rng.randint(-32767, 32767),
                 rng.randint(-32767, 32767), rng.randint(-1023, 1023), rng.randint(-32767, 32767) * 6.5,
                 rng.randint(0, 255), rng.randint(0, 255), rng.randint(0, 255), rng.randint(0, 255)]
                for k in range(1, pf1.REPEATS_MAX + 1) for i in range(periods) for sid in (6, 1 + i % 5)]
        self.assertLessEqual(2 * len(record.csv_gz(pf1.PRESS_HEADER, rows)), record.MAX_RAW_BYTES)

    def test_the_gate_is_in_the_record_schema(self):
        self.assertIn(pf1.GATE, record.load_schema(record.RECORD_SCHEMA)["properties"]["gate"]["enum"])
        record.preflight(pf1.GATE, os.path.join(_BENCH, "pf1_pinch_force.py"), started_at=STARTED,
                         rig=record.rig(_args(self.tmp, "claw")), parameters={}, notes="")


if __name__ == "__main__":
    unittest.main()
