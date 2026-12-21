# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Bench PF-1, the V1's quasi-static pinch force (``native/bench/pf1_pinch_force.py``), on B06's simulated V1 and
the simulator's clock: the points judged before anything is sent, the torque-limited press — the levels, the close
into a simulated gauge from the goals the servos hold, why it stops pushing (saturation, the current, the stall, the
limit, the time, missed readings), the limit restored on every way out —, the stop rules that end all motion, the
fit across the levels, the end by where the arm is, and the record written before anything ends the session. The
forces are measured at the bench; here the procedure, its safety and its arithmetic are.
"""

from __future__ import annotations

import argparse
import ast
import contextlib
import csv
import dataclasses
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
TORQUE_LIMIT = 48
MAX_TORQUE = {1: 800, 2: 800, 3: 800, 4: 800, 5: 800, 6: 150}    # tools/feetech_provision.py's EEPROM
# The CAD weight calculation's central masses against the URDF's the simulator's gravity uses (rg_h1_hold_home's
# CAD_LINKS: the URDF counts every servo at a steel density, about 2.2 times too heavy).
GRAVITY_SCALE = 0.45


def cad_like_gravity(joints):
    torques = fs.v1_gravity(joints)
    return None if torques is None else [GRAVITY_SCALE * t for t in torques]


def _args(tmp, point, **extra):
    base = dict(port="sim", arm_serial="V1-SIM", supply="sim", pc_model="sim", os_build="sim", cpu="sim",
                ram_gb=0, power="unknown", notes="", records_dir=tmp, point=point, levels=3, repeats=1,
                gauge="sim gauge")
    base.update(extra)
    return argparse.Namespace(**base)


class Gauge:
    """A gauge fixed in the gap, in the simulator's 1 ms servo loop: the joint stops at ``contact`` (a tick) when it
    moves in ``direction``, and its output changes by ``per_tick`` per mille for each tick its goal leads past the
    contact (its position loop pressing on a hard stop), from what gravity had it hold, and by ``friction`` per mille
    against the close all the way (the joint's gears); the simulator caps the output at the servo's ``Torque_Limit``.
    With a ``spring`` (per mille a tick) the gauge and the parts behind it give: the joint goes past contact to where
    its loop (``per_tick``, on its goal's lead past contact) and the spring push alike, ``per_tick × lead / (per_tick +
    spring)``, and no further than its ``Torque_Limit`` presses the spring; its output is the spring's. Taken off
    with ``remove``."""

    def __init__(self, sim, sid, direction, contact, per_tick, friction=0.0, spring=None):
        self.servo, self.direction, self.contact, self.per_tick = sim.servo(sid), direction, contact, per_tick
        self.friction, self.spring = friction, spring
        self._real = self.servo.step
        self.servo.step = self._step

    def _step(self, dt=fs.SIM_TICK_US / 1e6):
        moved = self._real(dt)
        s, direction = self.servo, self.direction
        lead = direction * (s.target() - self.contact)
        give = 0.0 if self.spring is None else max(0.0, min(self.per_tick * lead / (self.per_tick + self.spring),
                                                            s.torque_limit() / self.spring))
        past = direction * (s.reading() - self.contact)
        if past > give:
            s.p -= direction * (past - give)
            if direction * s.w > 0:
                s.w = 0.0
        if self.spring is None:
            s.external = -direction * (self.friction + self.per_tick * max(0, lead))
        else:
            s.external = -direction * (self.friction + self.spring * max(0, direction * (s.reading() - self.contact)))
        return moved

    def remove(self):
        self.servo.step = self._real
        self.servo.external = 0.0


def sag(sim, sid, per_tick):
    """A position loop that gives way under gravity: servo ``sid`` settles where its output, ``per_tick`` per mille
    a tick of error, holds gravity's load — its goal plus gravity's load over ``per_tick``. (The simulator's loop
    reaches its goal whatever the load.)"""
    servo = sim.servo(sid)
    real = servo.target

    def target():
        return real() + round(servo.load_gain * sim._gravity_torque(servo) / per_tick)

    servo.target = target


def start_ticks(point):
    """The point's start pose in ticks (sign +1 on every joint)."""
    return tuple(2048 + int(round(q / fs.TICK_RAD)) for q in point.start)


class _Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="bench_pf1_")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.clock = fs.SimClock()

    def simulated_v1(self):
        sim = fs.v1_arm(state="provisioned", present=arm_cases.HOME_TICKS, clock=self.clock, gravity=False)
        sim.gravity = cad_like_gravity
        return sim

    def bench(self, sim, tower_kit=True):
        """A bench arm as a test builds it: leaving it switches the torque off unless ``run`` keeps it (``main``
        builds it keeping the torque from the start; ``test_main_asks_through_the_one_keyboard_reader…``)."""
        bus = bench_bus.open_bus("sim", fb=driver_ast.load_bus(self.clock.time_module()),
                                 serial_factory=sim.serial_factory())
        return bench_arm.BenchArm(bus, time_module=self.clock.time_module(), say=lambda _t: None, tower_kit=tower_kit)


class PF1Session:
    """One PF-1 session on a simulated V1 (gravity at the CAD masses) that lies at HOME, with the tower kit; every
    step logged in order: ``("glide_home", ok)``, ``("glide_to", target, writes so far, the pressing servo's
    Torque_Limit then)``, ``("halt", packets so far, writes so far)``, ``("ask", prompt, torqued, packets so far,
    records written)``, ``("torque_off",)``.
    ``gauge_at`` puts a ``Gauge`` that many ticks into the close from the start (None: no gauge) with ``per_tick``;
    the operator takes it out at ``HOME_PROMPT``. ``events`` maps the n-th read of a servo's feedback to
    ``f(session)``, which runs before that read; ``fail_left`` fails that many of the pressing servo's next feedback
    reads (a missed reply). Answers: by the prompt's first words (``by_prompt``, each taken once), else ``default``;
    an exception class is raised, a function is called with the session. ``leave()`` is ``main``'s ``with`` block
    ending."""

    def __init__(self, case, name, *, gauge_at=40, per_tick=50.0, friction=0.0, spring=None, levels=3, repeats=1,
                 by_prompt=None, default="", events=None, end_refused=False, out=None):
        self.case, self.point = case, pf1.POINTS[name]
        case.clock = fs.SimClock()
        self.sim = case.simulated_v1()
        self.arm = case.bench(self.sim)
        self.records = tempfile.mkdtemp(prefix="bench_pf1_rec_")
        case.addCleanup(shutil.rmtree, self.records, True)
        self.args = _args(self.records, name, levels=levels, repeats=repeats)
        self.sid = self.arm.driver["SERVO_IDS"][self.point.joint - 1]
        self.gauge = None
        if gauge_at is not None:
            contact = start_ticks(self.point)[self.point.joint - 1] + self.point.direction * gauge_at
            self.gauge = Gauge(self.sim, self.sid, self.point.direction, contact, per_tick, friction, spring)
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

        def glide_to(target, duration_s, on_tick=None, **kw):
            self.log.append(("glide_to", tuple(round(v, 4) for v in target), len(self.sim.write_log), self.limit()))
            return real_to(target, duration_s, on_tick, **kw)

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
            self.log.append(("halt", len(self.sim.packets), len(self.sim.write_log)))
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

    def limit(self):
        """The pressing servo's RAM Torque_Limit now."""
        return self.sim.servo(self.sid).peek(TORQUE_LIMIT, 2)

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


def _rows(doc, sid, phase=None, close=None):
    return [r for r in doc["_raw"]["press"] if r["sid"] == str(sid) and r["ok"] == "1"
            and (phase is None or r["phase"] == phase) and (close is None or r["close"] == str(close))]


def _protection(max_torque, overload_torque=80):
    return {"max_torque_limit": max_torque, "overload_torque": overload_torque}


# ── the points, judged before anything is sent ──────────────────────────────────
class ThePoints(_Case):
    def setUp(self):
        super().setUp()
        self.arm = self.bench(self.simulated_v1())
        self.flat = self.bench(self.simulated_v1(), tower_kit=False)

    def test_the_three_points(self):
        """The claw closes on its own close command (``_FIXED_CATALOG_V1``'s 0.05) from HOME with the claw open, the
        elbow folds the level forearm down in front of the upright upper arm, the shoulder leans the upright upper arm
        forward toward the base; only the closing joint moves, every other one holds its start value. Each point says
        where a hand supports the arm, never between the arm and the gauge."""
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
                self.assertGreater(point.direction * (point.limit - point.start[point.joint - 1]), 0)
                for i, value in enumerate(point.start[:5] + (point.limit,)):
                    index = i if i < 5 else point.joint - 1
                    lo, hi = d["JOINT_LIMITS_RAD"][index]
                    self.assertTrue(lo <= value <= hi)
                    self.assertEqual(d["rad_to_command_tick"](value, 1), d["rad_to_tick"](value, 1))
                self.assertIn("never held by hand", point.setup)
                self.assertIn("never between", point.support)
                if 2 <= point.joint <= 4:
                    for value in (point.start[point.joint - 1], point.limit):
                        pose = list(point.start[:5])
                        pose[point.joint - 1] = value
                        gravity = rg.holding_torques(self.arm.geometry, pose)[point.joint - 2]
                        self.assertGreater(point.direction * gravity, 0.0,
                                           "gravity helps the close: the press never lifts the arm")
        self.assertNotIn("under the forearm", elbow.support, "under the forearm is the gauge's gap at the elbow")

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
            with self.subTest(point=point.name):
                self.assertGreaterEqual(geometry.swept_self_clearance(home, list(point.start)),
                                        rg.POSE_SELF_CLEARANCE_M)
                self.assertGreaterEqual(geometry.swept_self_clearance(list(point.start), pf1.close_target(point)),
                                        rg.POSE_SELF_CLEARANCE_M)

    def test_a_point_whose_way_or_close_is_unsafe_is_refused(self):
        elbow = pf1.POINTS["elbow"]

        def point(name, joint, direction, start, limit):
            return dataclasses.replace(elbow, name=name, joint=joint, direction=direction, start=start, limit=limit)
        cases = (
            ("the close into the table", point("elbow", 3, -1, elbow.start, 0.4), "into the table"),
            ("a limit outside the driver's limits", point("elbow", 3, -1, elbow.start, -0.1),
             "outside the driver's limits"),
            ("a limit in the goal edge margin", point("shoulder", 2, 1, (0.0, 1.5708, 1.5708, 0.0, 0.0, 0.9), 3.05),
             "goal edge margin"),
            ("a start the tower check refuses", point("shoulder", 2, 1, (0.0, 1.5708, 2.85, 1.0, 0.0, 0.9), 2.0),
             "tower check"),
            ("a limit behind the start", point("elbow", 3, -1, elbow.start, 1.6), "closing direction"),
            ("a close the tower check refuses", point("shoulder", 2, -1, elbow.start, 0.3),
             "tower check answers refused for the close"),
        )
        for what, bad, words in cases:
            with self.subTest(what):
                refusal = pf1.point_refusal(self.arm, bad)
                self.assertIsNotNone(refusal)
                self.assertIn(words, refusal)
        for what, bad, _words in cases[3:6:2]:
            with self.subTest(what, tower_kit=False):
                self.assertIsNone(pf1.point_refusal(self.flat, bad), "the tower check only with the tower kit")

    def test_the_gauge_places_the_setup_names_are_reached(self):
        """MINOR-C: a gauge head 10 mm off the face that closes, anywhere the setup and README §15 allow, is reached by
        that face (the driver's box model) with at least twice the stall's lead of the close left for the push, before
        any other link: the shoulder 80–120 mm above its axis (under about 51 mm the close never presses, from about
        140 mm the forearm comes first), the elbow 20–200 mm along the forearm from its axis, the claw's driven blade
        at least 15 mm from its pivot (by the arc: no link box holds a blade alone)."""
        fg = self.arm.geometry

        def rotated_t(rot, v):
            return [sum(rot[k][i] * v[k] for k in range(3)) for i in range(3)]

        def head(point, along, face):
            """The head's centre: 10 mm off the face (link-frame coordinate ``face`` on the side axis) at ``along``
            on the link's length axis, in the start pose."""
            j = point.joint
            rot, pos = fg.link_frames(list(point.start[:5]))[j]
            side, length = (1, 0) if j == 2 else (0, 1)
            local = [0.0, 0.0, 0.0]
            local[length], local[side] = along, face + (0.010 if face > 0 else -0.010)
            return [sum(rot[i][k] * local[k] for k in range(3)) + pos[i] for i in range(3)]

        def first_touch(point, g):
            j, out = point.joint, {}
            for k in range(1001):
                q = list(point.start[:5])
                q[j - 1] += (point.limit - point.start[j - 1]) * k / 1000
                frames = fg.link_frames(q)
                for link in range(j, 6):
                    lo, hi = fg.V1.boxes[link]
                    rot, pos = frames[link]
                    local = rotated_t(rot, [g[i] - pos[i] for i in range(3)])
                    if link not in out and all(lo[i] <= local[i] <= hi[i] for i in range(3)):
                        out[link] = abs(q[j - 1] - point.start[j - 1])
            return out

        places = {"shoulder": (fg.V1.boxes[2][0][1], (0.080, 0.100, 0.120)),
                  "elbow": (fg.V1.boxes[3][0][0], (0.020, 0.100, 0.200))}
        for name, (face, alongs) in places.items():
            point = pf1.POINTS[name]
            travel = abs(point.limit - point.start[point.joint - 1])
            for along in alongs:
                with self.subTest(point=name, along_mm=1000 * along):
                    touches = first_touch(point, head(point, along, face))
                    self.assertIn(point.joint, touches)
                    self.assertEqual(min(touches, key=touches.get), point.joint, touches)
                    self.assertGreaterEqual(travel - touches[point.joint], 2 * pf1.STALL_LEAD_RAD, touches)
        claw = pf1.POINTS["claw"]
        self.assertLessEqual(0.010 / 0.015, abs(claw.limit - claw.start[5]) - 2 * pf1.STALL_LEAD_RAD)
        self.assertIn("80 to 120 mm above the shoulder axis", pf1.POINTS["shoulder"].setup)
        self.assertIn("20 to 200 mm from the elbow axis", pf1.POINTS["elbow"].setup)
        self.assertIn("at least 15 mm from its pivot", claw.setup)
        with open(os.path.join(_BENCH, "README.md"), encoding="utf-8") as fh:
            readme = " ".join(fh.read().split())
        for words in ("80 to 120 mm above the shoulder axis", "20 to 200 mm from the elbow axis",
                      "at least 15 mm from its pivot", "about 1.26 times"):
            self.assertIn(words, readme)

    def test_the_pace(self):
        """The close is the server's quintic, its peak at ``CLOSE_PEAK_RAD_S``: one period's goal step is under one
        tick, so every tick of the goal is judged before it is written."""
        d = self.arm.driver
        for point in pf1.POINTS.values():
            with self.subTest(point=point.name):
                travel = abs(point.limit - point.start[point.joint - 1])
                duration = pf1.close_duration(point)
                self.assertAlmostEqual(duration, bench_arm.QUINTIC_PEAK_VELOCITY_FACTOR * travel / pf1.CLOSE_PEAK_RAD_S)
                leg = bench_arm.quintic_leg([0.0], [travel], duration)
                steps = [b[0][0] - a[0][0] for a, b in zip(leg, leg[1:])]
                self.assertLessEqual(max(steps) / (duration / len(leg)), pf1.CLOSE_PEAK_RAD_S * 1.0001)
        self.assertLess(pf1.CLOSE_PEAK_RAD_S / d["LOOP_HZ"], d["RAD_PER_TICK"])

    def test_the_hold_is_quasi_static(self):
        """The press is held at least twice as long as a contact needs to count as quasi-static (a clamping)."""
        self.assertEqual(pf1.QUASI_STATIC_S, 0.5)
        self.assertGreaterEqual(pf1.HOLD_S, 2 * pf1.QUASI_STATIC_S)

    def test_a_slipping_gauge_lets_the_arm_jump_little(self):
        """The wind-up bound: if the gauge slips, the pressing joint jumps at most ``STALL_LEAD_RAD``, which moves the
        farthest corner of the links it carries at most ``SLIP_JUMP_MAX_M`` (the driver's box model at the start)."""
        for point in pf1.POINTS.values():
            with self.subTest(point=point.name):
                reach = pf1.moving_reach_m(self.arm, point)
                self.assertGreater(reach, 0.05)
                self.assertLessEqual(pf1.STALL_LEAD_RAD * reach, pf1.SLIP_JUMP_MAX_M)
        self.assertEqual(pf1.SLIP_JUMP_MAX_M, 0.03)


# ── the levels: below the stop line, above what the joint holds ─────────────────
class TheLevels(_Case):
    def test_the_levels_lie_between_twice_the_holding_load_and_below_the_stop_line(self):
        """``LEVELS`` levels evenly over the room between twice the joint's largest holding load over the close (and
        ``LEVEL_FLOOR_FRACTION`` of its Max_Torque_Limit) and ``LEVEL_TOP_FRACTION`` of its overload threshold, which
        lies under RG-H1's stop line: the servo never outputs more than its limit, so the press never reaches it."""
        arm = _protection(800)
        self.assertEqual(pf1.press_levels(arm, 100.0, 3), [200, 356, 512])
        self.assertEqual(pf1.press_levels(arm, 10.0, 3), [80, 296, 512], "the floor: 10 % of Max_Torque_Limit")
        self.assertEqual(pf1.press_levels(arm, 300.0, 3), [], "no room: the joint holds too much here")
        self.assertEqual(pf1.press_levels(_protection(150), 0.0, 3), [15, 56, 96])
        self.assertEqual(pf1.press_levels(arm, 100.0, 2), [200, 512])
        self.assertEqual(pf1.press_levels(arm, 100.0, 3, current_top=400.7), [200, 300, 400],
                         "never above the load that draws the current line")
        self.assertEqual(pf1.press_levels(arm, 100.0, 3, current_top=190.0), [], "no room under the current line")
        reading = bench_bus.Health(3, True, current_raw=160, load_raw=-200)
        self.assertAlmostEqual(pf1.current_per_permille(reading, 640.0), 160 * 6.5 / 200)
        self.assertIsNone(pf1.current_per_permille(bench_bus.Health(6, True, current_raw=1, load_raw=5), 120.0),
                          "a load under 5 % of the threshold gives no ratio")
        for protection, holding in ((arm, 0.0), (arm, 250.0), (_protection(150), 0.0), (_protection(150, 50), 3.0)):
            for n in (2, 3, 5):
                levels = pf1.press_levels(protection, holding, n)
                threshold = rg.overload_permille(protection)
                with self.subTest(protection=protection, holding=holding, n=n):
                    self.assertTrue(levels)
                    self.assertEqual(levels, sorted(set(levels)))
                    self.assertLess(levels[-1], rg.STOP_LOAD_FRACTION * threshold, "below the stop line")
                    self.assertLessEqual(levels[-1], pf1.LEVEL_TOP_FRACTION * threshold)
                    self.assertGreaterEqual(levels[0], pf1.HOLD_LOAD_FACTOR * holding)
        self.assertEqual((pf1.LEVEL_TOP_FRACTION, pf1.HOLD_LOAD_FACTOR, pf1.LEVEL_FLOOR_FRACTION), (0.8, 2.0, 0.1))

    def test_the_levels_at_each_current_scale(self):
        """MAJOR-A: at the STS3250's 4.2 A stall current (4.2 mA per mille) the elbow and the shoulder still get their
        levels — the current ceiling at 80 % of the trip, like the load's, and the shoulder's close ending at 1.8 rad —
        and at every scale each level lies under the load that draws the ceiling and under the stop line."""
        arm = self.bench(self.simulated_v1())
        trip = rg.stop_currents_ma()[2] / rg.STOP_CURRENT_FRACTION
        expected = {4.2: {"elbow": [303, 343, 383], "shoulder": [270, 326, 383]}}
        for ma_per_permille in (2.6, 4.2, 5.0):
            for name in ("elbow", "shoulder"):
                point = pf1.POINTS[name]
                start_nm = abs(rg.holding_torques(arm.geometry, point.start[:5])[point.joint - 2])
                holding = pf1.holding_permille(arm, point, start_nm * 1000.0 / pf1.STALL_TORQUE_NM[point.joint])
                top = pf1.current_line(rg.stop_currents_ma()[point.joint]) / ma_per_permille
                levels = pf1.press_levels(_protection(800), holding, 3, top)
                with self.subTest(ma_per_permille=ma_per_permille, point=name):
                    self.assertGreaterEqual(len(levels), 2)
                    self.assertLessEqual(levels[-1] * ma_per_permille, pf1.CURRENT_FRACTION * trip + 1e-6)
                    self.assertLess(levels[-1], rg.STOP_LOAD_FRACTION * 640)
                    if ma_per_permille in expected:
                        self.assertEqual(levels, expected[ma_per_permille][name])
        self.assertEqual((pf1.CURRENT_FRACTION, pf1.POINTS["shoulder"].limit), (0.8, 1.8))
        self.assertEqual(pf1.CURRENT_FRACTION, pf1.LEVEL_TOP_FRACTION)
        self.assertLess(pf1.CURRENT_FRACTION, rg.STOP_CURRENT_FRACTION)

    def test_every_level_lifts_the_arm_back_through_the_release(self):
        """MINOR-A: the release runs at the level just pressed and retraces the close, so the lowest level must lift
        the arm back against gravity: at the CAD masses it is twice the most the joint holds over the close; with
        every link 25 % heavier and the release's own acceleration (the whole carried mass at the farthest corner,
        the quintic's peak over the close's travel and the stall's lead in ``MOVE_DURATION_S``) at least 1.5 times
        it; the elbow's also above the 250 per mille the verifier estimated."""
        arm = self.bench(self.simulated_v1())
        for name in ("elbow", "shoulder"):
            point = pf1.POINTS[name]
            per_nm = 1000.0 / pf1.STALL_TORQUE_NM[point.joint]
            start_nm = abs(rg.holding_torques(arm.geometry, point.start[:5])[point.joint - 2])
            for ma_per_permille in (2.6, 4.2):
                holding = pf1.holding_permille(arm, point, start_nm * per_nm)
                top = pf1.current_line(rg.stop_currents_ma()[point.joint]) / ma_per_permille
                lowest = pf1.press_levels(_protection(800), holding, 3, top)[0]
                carried = sum(kg for frame, kg, _com in rg.CAD_MASSES if frame >= point.joint)
                travel = abs(point.limit - point.start[point.joint - 1]) + pf1.STALL_LEAD_RAD
                accel = 10.0 / 3 ** 0.5 * travel / rg.MOVE_DURATION_S ** 2
                inertia_nm = 1.25 * carried * pf1.moving_reach_m(arm, point) ** 2 * accel
                need = (1.25 * pf1.cad_peak_nm(arm, point) + inertia_nm) * per_nm
                with self.subTest(point=name, ma_per_permille=ma_per_permille):
                    self.assertGreaterEqual(lowest, 2 * pf1.cad_peak_nm(arm, point) * per_nm)
                    self.assertGreaterEqual(lowest, 1.5 * need, (lowest, need))
                    if name == "elbow":
                        self.assertGreater(lowest, 250)

    def test_the_holding_load_over_the_close(self):
        """The CAD weight calculation's gravity on the pressing joint at its largest over the close, in per mille of
        the servo's output by the larger of what the servo measured at the start and the vendor's stall torque; the
        claw holds nothing."""
        arm = self.bench(self.simulated_v1())
        elbow, shoulder = pf1.POINTS["elbow"], pf1.POINTS["shoulder"]
        start_nm = abs(rg.holding_torques(arm.geometry, elbow.start[:5])[1])
        self.assertAlmostEqual(pf1.holding_permille(arm, elbow, 183.0), 183.0 * pf1.cad_peak_nm(arm, elbow) / start_nm)
        vendor = 1000.0 / pf1.STALL_TORQUE_NM[3]
        self.assertAlmostEqual(pf1.holding_permille(arm, elbow, -20.0), vendor * pf1.cad_peak_nm(arm, elbow),
                               msg="never below the vendor's figure")
        self.assertGreater(pf1.cad_peak_nm(arm, shoulder), abs(rg.holding_torques(arm.geometry,
                                                                                  shoulder.start[:5])[0]),
                           "the shoulder's gravity grows over its close")
        self.assertEqual(pf1.holding_permille(arm, pf1.POINTS["claw"], 40.0), 0.0)


# ── the close, the hold, the release, and the record ────────────────────────────
class ThePress(_Case):
    def test_a_press_at_each_point(self):
        """Each point on a gauge 40 ticks into the close: three levels, the top one first, each written into the
        pressing servo's RAM Torque_Limit and read back; the push ends when the servo saturates at it (or at the
        current line), never past the level or the stop line; the hold;
        the release at the level from the goals the servos hold, the pressing joint found at the start, and only
        then the limit restored to Max_Torque_Limit (no let-off on the way); the session ends at HOME with the question
        after the record, and only its answer lets the torque go off."""
        for name in ("claw", "elbow", "shoulder"):
            with self.subTest(point=name):
                session = PF1Session(self, name, by_prompt={"The lever": "50", "The contact area": "78.5"})
                self.assertEqual(session.run(), "no_bar")
                limp = [e for e in session.of("ask") if e[0] == bench_arm.LIMP_AT_END]
                self.assertEqual(len(limp), 1)
                self.assertTrue(limp[0][1], "asked while the arm still holds")
                self.assertEqual(limp[0][3], 1, "after the record")
                self.assertEqual(session.limit(), MAX_TORQUE[session.sid], "restored")
                session.leave()
                self.assertEqual([session.sim.torque(sid) for sid in SIX], [0] * 6, "the answer let it go off")
                doc = session.record()
                self.assertEqual((doc["gate"], doc["verdict_by_script"]), ("PF-1", "no_bar"))
                summary = doc["summary"]
                self.assertEqual((summary["point"], summary["servo"], summary["lever_mm"], summary["area_mm2"]),
                                 (name, session.sid, 50.0, 78.5))
                levels = summary["levels_permille"]
                self.assertEqual(len(levels), 3)
                self.assertEqual([c["level_permille"] for c in summary["closes"]], levels[::-1])
                stop = rg.STOP_LOAD_FRACTION * summary["overload_permille"][str(session.sid)]
                for close in summary["closes"]:
                    level = close["level_permille"]
                    self.assertIn(close["ended_by"], ("saturated", "current"))
                    self.assertEqual(close["torque_limit"]["read_back"], level)
                    self.assertEqual(close["torque_limit"]["restored"], MAX_TORQUE[session.sid])
                    self.assertTrue(close["released"])
                    mine = _rows(doc, session.sid, close=close["close"])
                    self.assertTrue(all(abs(int(r["load_permille"])) <= level for r in mine), "never past its level")
                    self.assertTrue(all(abs(int(r["load_permille"])) < stop for r in mine))
                    self.assertAlmostEqual(len(_rows(doc, session.sid, "hold", close["close"])), pf1.HOLD_S * 50,
                                           delta=1)
                    self.assertIsNotNone(close["contact"], "the joint stopped on the gauge")
                    self.assertGreater(close["stall_evidence"]["lead_growth_rad"], 0.0)
                    hold = sorted(abs(int(r["load_permille"])) for r in _rows(doc, session.sid, "hold", close["close"]))
                    self.assertEqual(close["press_permille"], (hold[(len(hold) - 1) // 2] + hold[len(hold) // 2]) / 2,
                                     "the press is the hold's median load, measured")
                    if session.point.joint != 6:
                        pose = list(session.point.start[:5])
                        pose[session.point.joint - 1] = close["contact"]["position_rad"]
                        gravity = rg.holding_torques(session.arm.geometry, pose)[session.point.joint - 2]
                        self.assertAlmostEqual(close["gravity_closing_nm_cad"],
                                               round(session.point.direction * gravity, 4))
                        self.assertGreater(close["gravity_closing_nm_cad"], 0.0, "it helps the close")
                self.assertEqual(summary["stop_rules"]["crossings"], 0)
                self.assertIsNone(summary["left_energised"])
                kinds = [k for k, *_rest in session.log if k not in ("ask", "halt")]
                self.assertEqual(kinds, ["glide_home"] + ["glide_to"] * 7 + ["glide_home", "torque_off"])
                self.assertEqual(session.of("glide_to")[1][0][session.point.joint - 1], session.point.limit,
                                 "the close is a leg to the limit")
                glides = session.of("glide_to")
                for close, close_glide, release_glide in zip(summary["closes"], glides[1::2], glides[2::2]):
                    self.assertEqual(close_glide[2], close["level_permille"], "the close runs at its level")
                    self.assertEqual(release_glide[2], close["level_permille"], "the release runs at it too")
                    between = session.sim.write_log[close_glide[1]:release_glide[1]]
                    self.assertEqual([w for w in between if w.sid == session.sid and w.instr == "WRITE"], [],
                                     "no let-off and no raise before the release")
                    after = [w for w in session.sim.write_log[release_glide[1]:] if w.sid == session.sid
                             and w.instr == "WRITE"]
                    self.assertEqual((after[0].addr, after[0].data[0] | after[0].data[1] << 8),
                                     (TORQUE_LIMIT, MAX_TORQUE[session.sid]), "raised once the release is at the start")

    def test_any_stiffness_stays_below_the_stop_line(self):
        """MAJOR-1: whatever the servo's stiffness, its output stops at the level written into its Torque_Limit; on
        the claw, whose stop line is 108 per mille, no close ends on a stop rule."""
        for per_tick in (10.0, 56.0, 60.0, 70.0, 110.0, 150.0, 1000.0):
            with self.subTest(per_tick=per_tick):
                session = PF1Session(self, "claw", per_tick=per_tick, levels=2)
                session.run()
                session.leave()
                doc = session.record()
                self.assertEqual(doc["summary"]["stop_rules"]["crossings"], 0)
                for close in doc["summary"]["closes"]:
                    self.assertEqual(close["ended_by"], "saturated")
                    loads = [abs(int(r["load_permille"])) for r in _rows(doc, 6, close=close["close"])]
                    self.assertLessEqual(max(loads), close["level_permille"])
                    self.assertLess(max(loads), rg.STOP_LOAD_FRACTION * 120)

    def test_the_record_carries_gravity_at_contact_and_the_fit(self):
        """MAJOR-2: each close records where the joint met the gauge and gravity's torque there in the closing
        direction (the CAD masses; positive helps the close); the summary fits the typed force against the press
        the servo measured over every level — slope, intercept, residuals — and extrapolates to Max_Torque_Limit from
        that slope, never from one point."""
        forces = {"Close 1: the gauge": "31", "Close 2: the gauge": "40,5", "Close 3: the gauge": "47"}
        session = PF1Session(self, "shoulder", by_prompt={"The lever": "100", **forces})
        session.run()
        session.leave()
        summary = session.record()["summary"]
        arm = session.arm
        points = []
        for close in summary["closes"]:
            contact = close["contact"]
            pose = list(session.point.start[:5])
            pose[1] = contact["position_rad"]
            expected = session.point.direction * rg.holding_torques(arm.geometry, pose)[0]
            self.assertAlmostEqual(close["gravity_closing_nm_cad"], round(expected, 4))
            self.assertGreater(close["gravity_closing_nm_cad"], 0.0)
            points.append((close["press_permille"], close["gauge_n"]))
        xs, ys = zip(*points)
        n = len(xs)
        mx, my = sum(xs) / n, sum(ys) / n
        slope = sum((x - mx) * (y - my) for x, y in points) / sum((x - mx) ** 2 for x in xs)
        intercept = my - slope * mx
        fit = summary["fit"]
        self.assertAlmostEqual(fit["slope_n_per_permille"], slope, places=6)
        self.assertAlmostEqual(fit["intercept_n"], intercept, places=4)
        self.assertEqual(len(fit["residuals_n"]), 3)
        self.assertAlmostEqual(sum(fit["residuals_n"]), 0.0, places=6)
        self.assertAlmostEqual(fit["at_max_torque_limit_n"], intercept + slope * 800, places=3)
        self.assertAlmostEqual(fit["at_max_torque_limit_nm"], (intercept + slope * 800) * 0.1, places=3)
        s_res = (sum(r * r for r in fit["residuals_n"]) / (n - 2)) ** 0.5
        sxx = sum((x - mx) ** 2 for x in xs)
        self.assertAlmostEqual(fit["at_max_torque_limit_se_n"], s_res * (1 + 1 / n + (800 - mx) ** 2 / sxx) ** 0.5,
                               places=3)
        self.assertAlmostEqual(fit["spread"], round(max(xs) / min(xs), 3))
        self.assertTrue(fit["spread_ok"])
        ratio = fit["ma_per_permille"]
        self.assertGreater(ratio, 0)
        trip_permille = 310 * 6.5 / ratio
        self.assertAlmostEqual(fit["at_trip_current_permille"], round(trip_permille, 1))
        self.assertAlmostEqual(fit["at_trip_current_n"], round(intercept + slope * trip_permille, 3), places=3)
        for close in summary["closes"]:
            self.assertAlmostEqual(close["load_share_of_max_torque"], round(close["press_permille"] / 800, 3))

    def test_the_force_at_the_trip_takes_the_holds_current(self):
        """The current per per mille the trip's force is read at is the holds': a joint that draws 39 mA (six reading
        steps) more while it moves (its motor turning) does not change it."""
        session = PF1Session(self, "shoulder", by_prompt={"Close 1: the gauge": "31", "Close 2: the gauge": "40",
                                                          "Close 3: the gauge": "47"})
        real = session.arm.feedback

        def feedback(sid, real=real):
            h = real(sid)
            if sid == 2 and h.ok and session.arm.node._traj_points:
                return dataclasses.replace(h, current_raw=h.current_raw + 6)
            return h
        session.arm.feedback = feedback
        session.run()
        session.leave()
        self.assertAlmostEqual(session.record()["summary"]["fit"]["ma_per_permille"], 2.6, delta=0.05)

    def test_a_fit_over_a_narrow_span_is_flagged(self):
        """Levels whose presses span less than 1.3 times: the fit says the extrapolation multiplies the gauge's
        noise. At 4.2 mA per mille the simulated elbow's room is 373 to 383 per mille."""
        with mock.patch.object(fs, "CURRENT_PER_LOAD", 4.2 / 6.5):
            session = PF1Session(self, "elbow", by_prompt={"Close 1: the gauge": "30", "Close 2: the gauge": "31",
                                                           "Close 3: the gauge": "32,5"})
            session.run()
        session.leave()
        summary = session.record()["summary"]
        levels = summary["levels_permille"]
        self.assertGreaterEqual(len(levels), 2)
        self.assertLessEqual(levels[-1], pf1.CURRENT_FRACTION * 310 * 6.5 / 4.2 + 1, "under the current ceiling")
        self.assertFalse(summary["fit"]["spread_ok"])
        self.assertIn("1.3", summary["fit"]["note"])

    def test_one_level_with_a_reading_makes_no_fit(self):
        session = PF1Session(self, "claw", levels=2, by_prompt={"Close 1: the gauge": "12"})
        session.run()
        session.leave()
        summary = session.record()["summary"]
        self.assertEqual([c["gauge_n"] for c in summary["closes"]], [12.0, None])
        self.assertIsNone(summary["fit"])
        self.assertIn("two levels", summary["fit_note"])

    def test_levels_and_repeats(self):
        session = PF1Session(self, "claw", levels=2, repeats=2)
        session.run()
        session.leave()
        closes = session.record()["summary"]["closes"]
        levels = [c["level_permille"] for c in closes]
        self.assertEqual(levels, sorted(levels, reverse=True), "the top level first")
        self.assertEqual(len(levels), 4)
        self.assertEqual(levels[0], levels[1])
        self.assertEqual(levels[2], levels[3])
        self.assertEqual(len([p for p in session.prompts() if p.startswith("Close ") and "Enter to close" in p]), 4)
        self.assertEqual(pf1.parse_args(["--bench", "--port", "COM7", "--point", "claw"]).levels, pf1.LEVELS)
        self.assertEqual((pf1.LEVELS, pf1.REPEATS), (3, 1))

    def test_the_stall_ends_the_push_and_nothing_winds_up_past_it(self):
        """A servo too soft to saturate (2 per mille a tick): the push ends when its goal leads it by
        ``STALL_LEAD_RAD`` more than at the start of the close, and no goal written to it, in the push or the hold,
        leads the gauge by more than that and a tick."""
        session = PF1Session(self, "elbow", per_tick=2.0, levels=2)
        session.run()
        session.leave()
        doc = session.record()
        for close in doc["summary"]["closes"]:
            self.assertEqual(close["ended_by"], "stall")
            self.assertLess(close["press_permille"], close["level_permille"], "the press measured, not the level")
            evidence = close["stall_evidence"]
            self.assertGreaterEqual(evidence["lead_growth_rad"], pf1.STALL_LEAD_RAD)
            self.assertLess(abs(evidence["advance_rad"]), evidence["goal_advance_rad"])
        contact, direction = session.gauge.contact, session.point.direction
        lead_ticks = pf1.STALL_LEAD_RAD / fs.TICK_RAD
        glides = session.of("glide_to")
        for close, release in ((glides[1], glides[2]), (glides[3], glides[4])):
            goals = session.written_goals(close[1], release[1])
            self.assertTrue(goals)
            self.assertLessEqual(max(direction * (g - contact) for g in goals), lead_ticks + 1)

    def test_the_current_ends_the_push(self):
        """The current line (``CURRENT_FRACTION`` of the trip) as a second layer, read by its size: a servo that
        reports its current with a sign ends the push the same way. The claw's stop current set to 60 mA here (its
        line, 53.3 mA, lies more than a reading's 6.5 mA step under it) and its current to 5 mA per per mille, so the
        line (about 11 per mille) comes before either level saturates."""
        stop = {**rg.stop_currents_ma(), 6: 60.0}
        for sign in (1, -1):
            with (self.subTest(sign=sign), mock.patch.object(rg, "stop_currents_ma", lambda: dict(stop)),
                  mock.patch.object(fs, "CURRENT_PER_LOAD", 5.0 / 6.5)):
                session = PF1Session(self, "claw", per_tick=1.0, levels=2)
                if sign < 0:
                    real = session.arm.feedback

                    def feedback(sid, real=real):
                        h = real(sid)
                        return dataclasses.replace(h, current_raw=-h.current_raw) if h.ok and sid == 6 else h
                    session.arm.feedback = feedback
                session.run()
                session.leave()
                doc = session.record()
                line = doc["parameters"]["current_line_ma"]["6"]
                for close in doc["summary"]["closes"]:
                    self.assertEqual(close["ended_by"], "current")
                    self.assertGreaterEqual(abs(close["push"]["current_ma"]), line)

    def test_without_a_gauge_the_close_ends_at_its_limit(self):
        session = PF1Session(self, "elbow", gauge_at=None, levels=2)
        session.run()
        session.leave()
        for close in session.record()["summary"]["closes"]:
            self.assertEqual(close["ended_by"], "limit")
            self.assertAlmostEqual(close["push"]["position_rad"], pf1.POINTS["elbow"].limit, delta=0.03)
            self.assertIsNone(close["contact"])

    def test_the_time_limit_ends_the_push(self):
        with mock.patch.object(pf1, "CLOSE_TIME_FACTOR", 0.05):
            session = PF1Session(self, "shoulder", gauge_at=None, levels=2)
            session.run()
        session.leave()
        self.assertEqual([c["ended_by"] for c in session.record()["summary"]["closes"]], ["time", "time"])

    def test_two_missed_readings_in_a_row_end_the_push_and_one_does_not(self):
        for drops, ended_by in ((1, "saturated"), (2, "unread")):
            with self.subTest(drops=drops):
                def miss(session, drops=drops):
                    session.fail_left = drops
                session = PF1Session(self, "claw", levels=2, events={400: miss})
                session.run()
                session.leave()
                self.assertEqual(session.record()["summary"]["closes"][0]["ended_by"], ended_by)

    def test_the_close_starts_from_the_goals_the_servos_hold(self):
        """MINOR-2: on a position loop that gives way under gravity (10 per mille a tick), the elbow rests below its
        goal; a close begun from that reading would move its goal down to it and drop the forearm by as much again.
        Begun from the goal the servo holds, the joint does not move in the close's first 0.3 s."""
        session = PF1Session(self, "elbow", gauge_at=None, levels=2)
        sag(session.sim, 3, 10.0)
        before, during = {}, {}

        def mark_before(s):
            before.setdefault("tick", s.sim.present(3))
            return ""

        def mark_during(s):
            during.setdefault("tick", s.sim.present(3))
        session.by_prompt["Close 1 of"] = mark_before
        session.events[2 * 15 + 1] = mark_during          # the close's period 15: 0.3 s
        session.run()
        session.leave()
        start = [(t - 2048) * fs.TICK_RAD for t in start_ticks(session.point)[:5]]
        self.assertGreater(abs(session.sim.servo(3).load_gain * cad_like_gravity(start)[1] / 10), 5,
                           "the sag the model gives is many ticks")
        self.assertLessEqual(abs(during["tick"] - before["tick"]), 2)

    def test_a_corrupted_held_goal_is_never_where_the_close_begins(self):
        """MINOR-2: the goals a close begins at come from two reads that agree tick for tick; one read whose servo-2
        value is 200 ticks off (a corruption the one-byte checksum let through) is read again, and no goal written to
        servo 2 during the close moves off the goal it held."""
        session = PF1Session(self, "elbow", levels=2)
        real, fb, held = session.arm.bus.sync_read, session.arm.fb, {}

        def sync_read(addr, length, ids, real=real):
            replies = real(addr, length, ids)
            if addr == fb.REG_GOAL_POSITION and "corrupted" not in held and 2 in replies:
                held["corrupted"] = True
                error, data = replies[2]
                replies = {**replies, 2: (error, fb.le16(fb.from_le16(data[0], data[1]) + 200))}
            return replies
        session.arm.bus.sync_read = sync_read

        def mark(s):
            held.setdefault("goal", s.sim.servo(2).goal())
            return ""
        session.by_prompt["Close 1 of"] = mark
        session.run()
        session.leave()
        self.assertTrue(held["corrupted"])
        (_close, close_mark, _l1), (_release, release_mark, _l2) = session.of("glide_to")[1:3]
        goals = [w.data[1] | w.data[2] << 8 for w in session.sim.write_log[close_mark:release_mark]
                 if w.sid == 2 and w.addr == 41 and len(w.data) == 7]
        self.assertTrue(goals)
        self.assertLessEqual(max(abs(g - held["goal"]) for g in goals), 2)

    def test_the_claws_floor_is_twice_its_free_close_load(self):
        """MINOR-5: the claw's gears take 30 per mille to turn: the first close, at the top level, measures that in its
        free travel, and no later level lies under twice it (a level under the gears' friction would stall in free air
        and call it contact). The gauge 2 ticks from the start and a soft press (2 per mille a tick): the press after
        contact lasts longer than the free travel, and its rising load is not the gears'. Register 24, the servo's
        minimum starting torque, is read and recorded."""
        session = PF1Session(self, "claw", gauge_at=2, per_tick=2.0, friction=30.0)
        session.sim.servo(6).poke(24, 12)
        session.run()
        session.leave()
        summary = session.record()["summary"]
        closes = summary["closes"]
        self.assertEqual(closes[0]["level_permille"], max(c["level_permille"] for c in closes), "the top level first")
        free = summary["free_close_load_permille"]
        self.assertAlmostEqual(free, 30, delta=2)
        self.assertTrue(all(c["level_permille"] >= 2 * free for c in closes))
        self.assertEqual(summary["min_starting_torque_permille"], 12)

    def test_the_release_begins_at_the_goals_the_other_joints_hold(self):
        """MINOR-6: the release begins with every joint but the pressing one at the goal it holds, so a gravity-loaded
        neighbour (here the shoulder at the elbow point, its loop giving 10 per mille a tick from the first close on)
        does not dip toward the gauge in the release's first 0.3 s."""
        session = PF1Session(self, "elbow", levels=2,
                             by_prompt={"Close 1 of": lambda s: sag(s.sim, 2, 10.0) or ""})
        real, calls, ticks = session.arm.glide_to, [], {}

        def glide_to(target, duration_s, on_tick=None, **kw):
            calls.append(1)
            if len(calls) != 3:
                return real(target, duration_s, on_tick, **kw)

            def watch(a, k, t, on_tick=on_tick):
                if k in (0, 15):
                    ticks[k] = session.sim.present(2)
                if on_tick is not None:
                    on_tick(a, k, t)
            return real(target, duration_s, watch, **kw)
        session.arm.glide_to = glide_to
        session.run()
        session.leave()
        self.assertLessEqual(abs(ticks[15] - ticks[0]), 2)

    def test_a_load_above_its_limit_is_flagged_on_the_spot(self):
        """A hold load above the limit the servo read back means 48 does not cap its output: said at once, counted
        in the record."""
        session = PF1Session(self, "claw", levels=2)
        real = session.arm.feedback

        def feedback(sid, real=real):
            h = real(sid)
            if sid == 6 and h.ok and abs(h.load_raw) >= 15 and session.arm.node._traj_points == []:
                return dataclasses.replace(h, load_raw=h.load_raw + 5)     # under the claw's 108 stop line
            return h
        session.arm.feedback = feedback
        session.run()
        session.leave()
        self.assertIn("ABOVE ITS TORQUE LIMIT", session.out)
        self.assertGreater(session.record()["summary"]["closes"][0]["load_above_limit_samples"], 0)

    def test_the_baseline_is_two_readings_that_agree(self):
        """MINOR-4: the holding load the levels rest on comes from two readings at the start that agree; one stray
        reading (a corrupted reply the checksum let through) is not taken."""
        session = PF1Session(self, "elbow", levels=2)
        real, calls = session.arm.feedback, []

        def feedback(sid):
            h = real(sid)
            calls.append(sid)
            if sid == 3 and len(calls) == 1:
                return dataclasses.replace(h, load_raw=h.load_raw + 300)
            return h
        session.arm.feedback = feedback
        session.run()
        session.leave()
        summary = session.record()["summary"]
        true_load = session.sim.servo(3).load_gain * cad_like_gravity(
            [(t - 2048) * fs.TICK_RAD for t in start_ticks(session.point)[:5]])[1]
        self.assertAlmostEqual(summary["holding"]["load_at_start_permille"], true_load, delta=3)
        self.assertEqual(len(summary["closes"]), 2)


# ── the limit is restored on every way out ──────────────────────────────────────
class TheLimitIsRestored(_Case):
    def _restored(self, session, raises=None):
        if raises is None:
            session.run()
        else:
            with self.assertRaises(raises):
                session.run()
        self.assertEqual(session.limit(), MAX_TORQUE[session.sid])
        session.leave()
        doc = session.record()
        self.assertEqual(doc["summary"]["closes"][-1]["torque_limit"]["restored"], MAX_TORQUE[session.sid])
        return doc

    def test_after_a_stop_rule_the_limit_stays_low_and_is_named(self):
        """MINOR-4 (owner OQ-FV-1, literal): after a stop rule nothing is written at all, the limit included; the end
        names it in capitals, and the 12 V cycle the operator is told to make reloads it."""
        session = PF1Session(self, "elbow", events={2 * 640 + 1: lambda s: s.sim.set_temperature(2, 61)})
        session.run()
        halt_writes = session.of("halt")[-1][1]
        self.assertEqual(session.sim.write_log[halt_writes:], [])
        self.assertIn("TORQUE LIMIT IS STILL", session.out)
        self.assertIn("12 V", session.out)
        session.leave()
        self.assertEqual(session.sim.write_log[halt_writes:], [])
        close = session.record()["summary"]["closes"][-1]
        self.assertEqual(session.limit(), close["level_permille"], "left at its level")
        self.assertIsNone(close["torque_limit"]["restored"])

    def test_ctrl_c_in_the_hold_lets_the_press_off_before_the_limit_goes_up(self):
        """The press still on (Ctrl+C in the hold, its goal about 19 ticks past the gauge on a loop of 20 per mille a
        tick): the way out sets the goal where the joint stands before it raises the limit."""
        session = PF1Session(self, "elbow", per_tick=20.0, levels=2)
        raises, real = self._raises(session), session.arm.hold

        def hold(seconds, on_tick=None):
            def interrupt(_session):
                raise KeyboardInterrupt
            if seconds == pf1.HOLD_S:
                session.events[session.feedbacks + 40] = interrupt
            return real(seconds, on_tick)
        session.arm.hold = hold
        doc = self._restored(session, KeyboardInterrupt)
        tolerance = doc["summary"]["holding"]["rest_tolerance_ticks"]
        raised = [(goal, present) for goal, present, limit in raises if limit == 800]
        self.assertEqual(len(raised), 1)
        self.assertLessEqual(abs(raised[0][0] - raised[0][1]), tolerance, raises)

    def test_after_ctrl_c_an_error_or_end_of_input(self):
        def interrupt(_session):
            raise KeyboardInterrupt

        def defect(_session):
            raise RuntimeError("a defect")
        for events, by_prompt, raises in (({700: interrupt}, {}, KeyboardInterrupt), ({700: defect}, {}, RuntimeError),
                                          ({}, {"Close 1: the gauge": EOFError}, EOFError)):
            with self.subTest(raises=raises.__name__):
                session = PF1Session(self, "shoulder", levels=2, events=events, by_prompt=by_prompt)
                self._restored(session, raises)

    def test_a_lost_read_back_still_restores(self):
        """MINOR-2: the level's write lands but its read-back is lost: no press, and the end restores the limit all the
        same — a write was attempted."""
        session = PF1Session(self, "elbow", levels=2)
        real = session.arm.bus.read
        lost = {}

        def read(sid, addr, length, real=real):
            if sid == 3 and addr == TORQUE_LIMIT and "lost" not in lost and session.limit() != 800:
                lost["lost"] = True
                raise session.arm.fb.FeetechBusError("no reply")
            return real(sid, addr, length)
        session.arm.bus.read = read
        session.run()
        self.assertTrue(lost)
        self.assertEqual(session.limit(), 800)
        session.leave()
        close = session.record()["summary"]["closes"][0]
        self.assertEqual(close["ended_by"], "limit_not_set")
        self.assertEqual(close["torque_limit"]["restored"], 800)

    def test_a_level_the_servo_does_not_take_presses_nothing(self):
        """R14, R15: the servo ignores the level's write, so 48 reads back its old value: the close is refused, never
        pressed at an unknown limit."""
        session = PF1Session(self, "elbow", levels=2)
        session.sim.ignore_writes(3, TORQUE_LIMIT, count=1)
        session.run()
        session.leave()
        close = session.record()["summary"]["closes"][0]
        self.assertEqual((close["ended_by"], close["torque_limit"]["read_back"]), ("limit_not_set", 800))
        self.assertEqual(len(session.of("glide_to")), 1, "no close")

    def test_a_servo_not_reading_torque_on_is_never_written(self):
        """R4: the pressing servo reads Torque_Enable 2 — after a Ctrl+C mid-close (the press still on), or after a
        level it did not take (no press): the end writes nothing to it, and says in capitals that its limit may still
        be low."""
        def limp_then_interrupt(session):
            session.sim.servo(3).poke(40, 2)
            session.mark = len(session.sim.write_log)
            raise KeyboardInterrupt
        session = PF1Session(self, "elbow", events={300: limp_then_interrupt})
        with self.assertRaises(KeyboardInterrupt):
            session.run()
        self.assertEqual([w for w in session.sim.write_log[session.mark:] if w.sid == 3], [])
        self.assertIn("TORQUE LIMIT MAY STILL BE", session.out)
        session.leave()

        session = PF1Session(self, "elbow", levels=2)
        session.sim.ignore_writes(3, TORQUE_LIMIT, count=1)
        real = session.arm.bus.read

        def read(sid, addr, length, real=real):
            if sid == 3 and addr == TORQUE_LIMIT and not hasattr(session, "mark"):
                session.sim.servo(3).poke(40, 2)
                session.mark = len(session.sim.write_log)
            return real(sid, addr, length)
        session.arm.bus.read = read
        session.run()
        self.assertEqual([w for w in session.sim.write_log[session.mark:] if w.sid == 3], [])
        self.assertIn("TORQUE LIMIT MAY STILL BE", session.out)
        session.leave()

    def test_a_release_that_does_not_reach_the_start(self):
        """MINOR-1, MINOR-A: something stops the forearm 20 or 100 ticks short of the start on the release. The release
        runs at the level just pressed, so it pushes on the block with no more than that; the pressing joint (the
        claw's too) is checked against the start, so it is no arrival; the limit stays at the level, said in capitals
        for the 12 V power cycle, and the arm is left energised."""
        for short in (20, 100):
            with self.subTest(short=short):
                session = PF1Session(self, "elbow", levels=2)
                start_tick = start_ticks(session.point)[2]
                real, calls = session.arm.glide_to, []

                def glide_to(target, duration_s, on_tick=None, session=session, calls=calls, real=real,
                             start_tick=start_tick, short=short, **kw):
                    calls.append(1)
                    if len(calls) == 3:
                        session.blocker = Gauge(session.sim, 3, +1, start_tick - short, 50.0)
                    return real(target, duration_s, on_tick, **kw)
                session.arm.glide_to = glide_to
                session.run()
                release = session.of("glide_to")[2]
                level = release[2]
                self.assertLess(level, 800, "released at the level")
                self.assertEqual([w for w in session.sim.write_log[release[1]:] if w.addr == TORQUE_LIMIT], [])
                self.assertLessEqual(abs(session.sim.load(3)), level, "it pushes the block with the level at most")
                self.assertEqual(session.limit(), level)
                self.assertIn("TORQUE LIMIT IS STILL", session.out)
                session.leave()
                doc = session.record()
                self.assertFalse(doc["summary"]["closes"][0]["released"])
                self.assertIn("release", doc["summary"]["refused"])
                self.assertTrue(doc["summary"]["left_energised"])

    def test_a_release_held_at_its_level_near_the_start_leaves_the_limit_there(self):
        """NIT 2: something stops the forearm 5 ticks short of the start, inside the rest tolerance, and the loop (150
        per mille a tick) pushes on it with its whole level. At the start the joint must also read unloaded, at most
        80 % of the level on two steady readings, before the limit goes back up: so it stays at the level, said in
        capitals, and the arm is left energised."""
        session = PF1Session(self, "elbow", levels=2)
        start_tick = start_ticks(session.point)[2]
        real, calls = session.arm.glide_to, []

        def glide_to(target, duration_s, on_tick=None, **kw):
            calls.append(1)
            if len(calls) == 3:
                session.blocker = Gauge(session.sim, 3, +1, start_tick - 5, 150.0)
            return real(target, duration_s, on_tick, **kw)
        session.arm.glide_to = glide_to
        session.run()
        release = session.of("glide_to")[2]
        level = release[2]
        self.assertLessEqual(5, session.record()["summary"]["holding"]["rest_tolerance_ticks"], "inside the band")
        self.assertEqual([w for w in session.sim.write_log[release[1]:] if w.addr == TORQUE_LIMIT], [])
        self.assertEqual(session.limit(), level)
        self.assertIn("TORQUE LIMIT IS STILL", session.out)
        session.leave()
        doc = session.record()
        self.assertFalse(doc["summary"]["closes"][0]["released"])
        self.assertTrue(doc["summary"]["left_energised"])

    def test_a_load_that_rises_on_the_second_reading_at_the_start_leaves_the_limit_there(self):
        """The release's end reads the pressing joint free once, then loaded to 90 % of the level (something settles
        against it): both steady readings must be free, so the limit stays at the level, said in capitals."""
        session = PF1Session(self, "elbow", levels=2)
        real_to, real_feedback, reads = session.arm.glide_to, session.arm.feedback, []

        def glide_to(target, duration_s, on_tick=None, **kw):
            glide = real_to(target, duration_s, on_tick, **kw)
            if len(session.of("glide_to")) == 3:
                reads.append(0)
            return glide

        def feedback(sid, real=real_feedback):
            h = real(sid)
            if reads and sid == 3 and h.ok:
                reads[0] += 1
                if reads[0] > 2:
                    return dataclasses.replace(h, load_raw=int(0.9 * session.limit()))
            return h
        session.arm.glide_to, session.arm.feedback = glide_to, feedback
        session.run()
        release = session.of("glide_to")[2]
        self.assertEqual([w for w in session.sim.write_log[release[1]:] if w.addr == TORQUE_LIMIT], [])
        self.assertEqual(session.limit(), release[2])
        self.assertIn("TORQUE LIMIT IS STILL", session.out)
        session.leave()

    def test_a_reset_on_the_way_back_leaves_the_limit_at_the_level(self):
        """Servo 4 resets half a second into the first release: nothing more is sent, the pressing servo's limit
        included, which the end names at the level for the 12 V power cycle."""
        session = PF1Session(self, "elbow", levels=2)
        real, calls = session.arm.glide_to, []

        def glide_to(target, duration_s, on_tick=None, **kw):
            calls.append(1)
            if len(calls) != 3:
                return real(target, duration_s, on_tick, **kw)

            def watch(a, k, t, on_tick=on_tick):
                if k == 25:
                    session.mark = len(session.sim.write_log)
                    session.sim.brown_out([4])
                on_tick(a, k, t)
            return real(target, duration_s, watch, **kw)
        session.arm.glide_to = glide_to
        session.run()
        session.leave()
        level = session.record()["summary"]["closes"][0]["level_permille"]
        self.assertEqual(session.sim.write_log[session.mark:], [])
        self.assertEqual(session.limit(), level)
        self.assertIn(f"TORQUE LIMIT IS STILL {level} PER MILLE: nothing is sent after a servo reset", session.out)

    def _raises(self, session):
        """Every write of the pressing servo's Torque_Limit, as ``(goal, present, limit)`` once it is applied."""
        raises, sid = [], session.sid
        session.sim.on_write(TORQUE_LIMIT, None, lambda sim: raises.append(
            (sim.servo(sid).goal(), sim.present(sid), sim.servo(sid).peek(TORQUE_LIMIT, 2))), once=False)
        return raises

    def _interrupted_in_the_hold(self, session, first=None):
        """Ctrl+C 40 readings into the first hold, ``first(session)`` just before it: the end lets the press off
        (``Press.let_off``)."""
        real = session.arm.hold

        def hold(seconds, on_tick=None):
            def interrupt(_session):
                if first is not None:
                    first(session)
                raise KeyboardInterrupt
            if seconds == pf1.HOLD_S and not hasattr(session, "interrupted"):
                session.interrupted = True
                session.events[session.feedbacks + 40] = interrupt
            return real(seconds, on_tick)
        session.arm.hold = hold

    def _on_the_let_off(self, session, action):
        """``action(session)`` once, right after the let-off's goal write."""
        real = session.arm.bus.write

        def write(sid, addr, data, real=real):
            out = real(sid, addr, data)
            if sid == session.sid and addr == 41 and len(data) == 7 and not hasattr(session, "acted"):
                session.acted = True
                action(session)
            return out
        session.arm.bus.write = write

    def test_a_hold_still_goal_the_servo_did_not_take_raises_nothing(self):
        """Ctrl+C in the hold, and the let-off's goal write is lost (the servo ignores it): its goal still leads into
        the gauge, so the limit is never raised — on a loop of 20 per mille a tick still at its level (about 19 ticks),
        and on one of 2 whose push ended at the stall, its load far under the level, so the goal read back alone
        decides."""
        for per_tick in (20.0, 2.0):
            with self.subTest(per_tick=per_tick):
                session = PF1Session(self, "elbow", per_tick=per_tick, levels=2)
                raises = self._raises(session)
                self._interrupted_in_the_hold(session, lambda s: s.sim.ignore_writes(3, 42, count=1))
                with self.assertRaises(KeyboardInterrupt):
                    session.run()
                session.leave()
                level = session.record()["summary"]["closes"][0]["level_permille"]
                self.assertEqual([limit for _goal, _present, limit in raises], [level], "only the level was written")
                self.assertIn("TORQUE LIMIT MAY STILL BE", session.out)

    def test_a_joint_pushed_further_into_the_gauge_raises_nothing(self):
        """Ctrl+C in the hold; the gauge slips away as the press lets off, and the joint, on a loop that gives way
        under gravity (5 per mille a tick), comes to rest tens of ticks further into the close than its hold-still
        goal — the forearm down, the upper arm forward —: not let off, the limit stays at the level, said in
        capitals."""
        for name in ("elbow", "shoulder"):
            with self.subTest(point=name):
                session = PF1Session(self, name, levels=2)
                raises = self._raises(session)
                self._interrupted_in_the_hold(session)

                def slip(s):
                    s.gauge.remove()
                    sag(s.sim, s.sid, 5.0)
                self._on_the_let_off(session, slip)
                with self.assertRaises(KeyboardInterrupt):
                    session.run()
                session.leave()
                self.assertTrue(session.acted)
                level = session.record()["summary"]["closes"][0]["level_permille"]
                self.assertEqual([limit for _goal, _present, limit in raises], [level], "only the level was written")
                self.assertIn("TORQUE LIMIT MAY STILL BE", session.out)

    def test_a_joint_pulled_back_beyond_the_press_lead_raises_nothing(self):
        """Ctrl+C in the hold; as the press lets off something pulls the claw 50 ticks back open, far more than the
        press's lead could spring it back: not let off, the limit stays at the level."""
        session = PF1Session(self, "claw", levels=2)
        self._interrupted_in_the_hold(session)

        def pull(s):
            servo = s.sim.servo(6)
            real = servo.target
            servo.target = lambda: real() + 50
        self._on_the_let_off(session, pull)
        with self.assertRaises(KeyboardInterrupt):
            session.run()
        session.leave()
        self.assertEqual(session.limit(), session.record()["summary"]["closes"][0]["level_permille"])
        self.assertIn("TORQUE LIMIT MAY STILL BE", session.out)

    def test_an_elastic_gauge_springs_back_and_is_let_off(self):
        """MINOR-B, at each point: the gauge and the parts behind it give (a spring of 4 to 200 per mille a tick against
        a loop of 20 per mille a tick, and a loop of 5 on a spring of 5). Ctrl+C in the hold: set where it stands, the
        joint springs back away from the gauge — the claw open, the forearm up, the upper arm back —, which the let-off
        accepts up to the press's lead: on the soft pair beyond the rest tolerance a rule by distance alone allowed
        (the claw 10 ticks of its 20); its load drops under its cap, so the limit goes back up. A spring so soft that
        the claw still presses with more than 80 % of its level after it is not let off, the limit left low."""
        cases = [("claw", 20.0, 4.0, False), ("claw", 20.0, 20.0, True), ("claw", 20.0, 50.0, True)]
        cases += [(name, per_tick, spring, True) for name in ("claw", "elbow", "shoulder")
                  for per_tick, spring in ((20.0, 10.0), (20.0, 200.0), (5.0, 5.0))]
        for name, per_tick, spring, let_off in cases:
            with self.subTest(point=name, per_tick=per_tick, spring=spring):
                session = PF1Session(self, name, per_tick=per_tick, spring=spring, levels=2)
                self._interrupted_in_the_hold(session)
                with self.assertRaises(KeyboardInterrupt):
                    session.run()
                session.leave()
                summary = session.record()["summary"]
                close, cap = summary["closes"][0], MAX_TORQUE[session.sid]
                self.assertEqual(close["torque_limit"]["restored"] == cap, let_off)
                self.assertEqual(session.limit(), cap if let_off else close["level_permille"])
                if let_off:
                    back = -session.point.direction * (session.sim.present(session.sid) - close["let_off_tick"])
                    least = {5.0: summary["holding"]["rest_tolerance_ticks"] + 1, 10.0: 1, 20.0: 1}.get(spring, 0)
                    self.assertGreaterEqual(back, least, "sprang back away from the gauge")

    def test_a_pressing_servo_that_does_not_answer_is_left_to_the_power_cycle(self):
        """Its limit cannot be written: the end says, in capitals, that a 12 V power cycle restores it."""
        session = PF1Session(self, "claw", levels=2, events={2 * 640 + 1: lambda s: s.sim.set_silent(6)})
        session.run()
        self.assertIn("TORQUE LIMIT", session.out)
        self.assertIn("12 V", session.out)
        session.leave()
        self.assertIsNone(session.record()["summary"]["closes"][-1]["torque_limit"]["restored"])

    def test_a_power_cycle_reloads_the_limit_from_the_eeprom(self):
        """The register fact the end relies on (the vendor's memory table: Max_Torque_Limit, address 16, is copied
        into Torque_Limit, address 48, at power-on), as the simulator models it."""
        sim = self.simulated_v1()
        sim.servo(3).poke(TORQUE_LIMIT, 300, 2)
        sim.brown_out([3])
        self.assertEqual(sim.servo(3).peek(TORQUE_LIMIT, 2), 800)


# ── the stop rules: nothing moves after one ─────────────────────────────────────
def _on_sim(action):
    """An event (``PF1Session.events``) that acts on the simulator."""
    return lambda session: action(session.sim)


class StopRules(_Case):
    def _stopped(self, session, rule, sid, peak=True):
        """``session`` ran into stop rule ``rule`` on servo ``sid``: the warning in capitals with the bell; the push
        halted there, and after it no goal block is written and nothing is switched off — no release, no next close,
        no glide home, no question before a torque-off, not on the way out either; the operator asked for the peak
        with the 12 V off first and the point's own support (``peak``); the arm left energised, said in capitals with
        the point's support; the record names the rule."""
        session.run()
        self.assertIn("\a!!! STOP RULE CROSSED", session.out)
        warnings = [line for line in session.out.splitlines() if "STOP RULE CROSSED" in line]
        self.assertTrue(all(session.point.support in line for line in warnings), "the point's own support")
        self.assertTrue(all("keeps recording" not in line for line in warnings))
        halt_writes = session.of("halt")[-1][1]
        self.assertEqual(session.sim.write_log[halt_writes:], [], "nothing at all written after the stop rule")
        mark = session.of("halt")[-1][0]
        self.assertEqual(session.goal_writes(mark), [], "no goal written after the stop rule")
        self.assertEqual(session.torque_off_writes(), [])
        self.assertEqual(len(session.of("glide_to")), 2, "the way to the start and the close, nothing after")
        self.assertEqual(len(session.of("glide_home")), 1)
        self.assertNotIn(bench_arm.LIMP_AT_END, session.prompts())
        stopped_peak = pf1.STOPPED_PEAK_PROMPT.format(support=session.point.support)
        self.assertEqual(stopped_peak in session.prompts(), peak)
        if rule != "no_reading":          # a silent servo breaks the chain: the end then names who does not answer
            self.assertIn(session.point.support, session.out)
        session.leave()
        self.assertEqual(session.torque_off_writes(), [], "and the way out switches nothing off")
        self.assertEqual(session.sim.write_log[halt_writes:], [])
        doc = session.record()
        rows = doc["_raw"]["stop_rules"]
        self.assertTrue(any(r["rule"] == rule and r["sid"] == str(sid) for r in rows), rows)
        self.assertEqual(doc["summary"]["stop_rules"]["crossings"], len(rows))
        self.assertIsNotNone(doc["summary"]["left_energised"])
        return doc

    def test_each_stop_rule_in_the_close(self):
        cases = (
            ("temperature_c", 2, lambda sim: sim.set_temperature(2, 61)),
            ("flags", 3, lambda sim: sim.force_status_bits(3, 0x20)),
            ("status", 4, lambda sim: sim.force_status_bits(4, 0x02)),
            ("voltage_dv", 5, lambda sim: setattr(sim.servo(5), "voltage_dv", 100)),
            ("no_reading", 1, lambda sim: sim.set_silent(1)),
            ("current_ma", 2, lambda sim: sim.set_external_load(2, 700)),
            ("torque_off", 4, lambda sim: sim.brown_out([4])),
            ("torque_off", 5, lambda sim: sim.servo(5).poke(40, 2)),
        )
        for rule, sid, event in cases:
            with self.subTest(rule=rule, sid=sid):
                session = PF1Session(self, "elbow", events={200: _on_sim(event)})
                doc = self._stopped(session, rule, sid)
                self.assertEqual(doc["summary"]["closes"][0]["ended_by"], "stop_rule")

    def test_the_drivers_bus_fault_latch_alone(self):
        def latch(session):
            session.arm.node._bus_fault = True
        session = PF1Session(self, "elbow", events={200: latch})
        self._stopped(session, "bus_fault", 0)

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
        self.assertIn(doc["summary"]["closes"][0]["ended_by"], ("saturated", "current"),
                      "the push had ended; the hold stopped")

    def test_a_reset_is_caught_in_the_period_it_happens(self):
        """Every servo's Torque_Enable is read every period before its goal write: servo 4 resets (or reads 2) in a
        period whose round-robin reading is another servo's, and the next three are too; no goal is written after
        it."""
        for value in (0, 2):
            with self.subTest(torque_enable=value):
                session = PF1Session(self, "elbow")
                real, seen, marks = session.arm.feedback, [], {}

                def feedback(sid, real=real, seen=seen, marks=marks, value=value, session=session):
                    # When the pressing servo is read in a period whose round-robin reading will be servo 5 (the one
                    # before read 4), servo 4 resets: the round robin reaches it again four periods later.
                    if sid == 3 and len(seen) > 100 and seen[-1] == 4 and "reset" not in marks:
                        marks["reset"] = len(session.sim.packets)
                        if value:
                            session.sim.servo(4).poke(40, value)
                        else:
                            session.sim.brown_out([4])
                    seen.append(sid)
                    return real(sid)
                session.arm.feedback = feedback
                self._stopped(session, "torque_off", 4)
                self.assertEqual(session.goal_writes(marks["reset"]), [])

    def test_a_reset_before_the_close_starts_nothing(self):
        session = PF1Session(self, "elbow", by_prompt={"Close 1 of": lambda s: s.sim.brown_out([4]) or ""})
        session.run()
        self.assertEqual(len(session.of("glide_to")), 1, "the close never started")
        mark = [e for e in session.of("ask") if e[0].startswith("Close 1 of")][0][2]
        self.assertEqual(session.goal_writes(mark), [])
        self.assertEqual(session.limit(), 800, "no limit was written")
        session.leave()
        self.assertEqual(session.torque_off_writes(), [])
        doc = session.record()
        self.assertIsNotNone(doc["summary"]["reset"])
        self.assertEqual(doc["summary"]["closes"][0]["ended_by"], "reset")
        self.assertIn("A SERVO RESET", session.out)


# ── the end, by where the arm is; the record first ──────────────────────────────
class TheEnd(_Case):
    def _left(self, session, said=None):
        session.leave()
        self.assertEqual(session.torque_off_writes(), [])
        self.assertEqual(session.of("torque_off"), [])
        self.assertIn(said or pf1.LEFT_AWAY.format(support=session.point.support), session.out)
        self.assertNotIn(bench_arm.LIMP_AT_END, session.prompts())
        self.assertIn("THE ARM IS STILL ENERGISED", session.err)
        self.assertIn(session.point.support, session.err, "the exit line with the point's support")
        if session.point.name != "claw":
            self.assertNotIn("under the forearm", session.err)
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
        session = PF1Session(self, "elbow", levels=2, by_prompt={"Done:": ""})
        session.run()
        doc = self._left(session)
        self.assertEqual(doc["summary"]["end_glide"],
                         {"ok": False, "message": "stopped before its end: the arm does not read at its goal"})
        self.assertEqual(doc["summary"]["left_energised"], "the glide back to HOME was refused")

    def test_a_refused_glide_home_leaves_the_arm_energised(self):
        session = PF1Session(self, "elbow", levels=2, end_refused=True)
        session.run()
        self.assertEqual(session.of("glide_home")[-1], (False,))
        self.assertEqual(session.prompts()[-1], pf1.LEFT_PROMPT.format(support=session.point.support))
        doc = self._left(session)
        self.assertEqual(doc["summary"]["left_energised"], "the glide back to HOME was refused")

    def test_no_answer_at_home_leaves_the_arm_energised(self):
        session = PF1Session(self, "claw", levels=2, by_prompt={bench_arm.LIMP_AT_END: EOFError})
        with self.assertRaises(EOFError):
            session.run()
        session.leave()
        self.assertEqual(session.torque_off_writes(), [])
        self.assertIsNone(session.record()["summary"]["left_energised"])

    def test_a_reset_after_the_glide_home_is_found_at_the_end(self):
        """The end reads every servo's Torque_Enable afresh before it asks (``ArmState.at_end``): servo 2 resets
        right after the arm reached HOME, and the arm is left to the 12 V switch, never asked about or switched off."""
        session = PF1Session(self, "claw", levels=2)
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

    def test_a_ctrl_c_while_the_record_is_written_is_held_until_it_is(self):
        self.addCleanup(signal.signal, signal.SIGINT, signal.getsignal(signal.SIGINT))
        signal.signal(signal.SIGINT, signal.default_int_handler)
        real = record.write_record

        def interrupted_write(*a, **kw):
            signal.raise_signal(signal.SIGINT)
            return real(*a, **kw)

        for name, kw in (("elbow", {"end_refused": True}), ("claw", {})):
            with self.subTest(point=name):
                session = PF1Session(self, name, levels=2, **kw)
                with mock.patch.object(record, "write_record", interrupted_write), \
                        self.assertRaises(KeyboardInterrupt):
                    session.run()
                session.leave()
                session.record()
                self.assertEqual(bench_arm.LIMP_AT_END in session.prompts(), name == "claw")

    def test_a_defect_in_the_summary_keeps_the_record(self):
        session = PF1Session(self, "claw", levels=2)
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
        args = pf1.parse_args(self.BASE + ["--levels", "4", "--repeats", "2", "--gauge", "HP-200, 200 N, 0.1 N"])
        self.assertEqual((args.point, args.levels, args.repeats, args.gauge), ("claw", 4, 2, "HP-200, 200 N, 0.1 N"))
        for argv in (["--levels", "1"], ["--levels", str(pf1.LEVELS_MAX + 1)], ["--repeats", "0"],
                     ["--levels", "5", "--repeats", "3"], ["--point", "wrist"]):
            with self.subTest(argv=argv), self.assertRaises(SystemExit) as ctx, \
                    contextlib.redirect_stderr(io.StringIO()):
                pf1.parse_args(["--bench", "--port", "COM7", "--point", "claw"] + argv)
            self.assertEqual(ctx.exception.code, 2)

    def test_the_question_comes_before_any_packet_and_ctrl_c_there_sends_nothing(self):
        session = PF1Session(self, "claw", by_prompt={"Press Enter to go on": KeyboardInterrupt})
        with self.assertRaises(KeyboardInterrupt):
            session.run()
        self.assertTrue(session.of("ask")[0][0].startswith("Press Enter to go on"))
        self.assertEqual(session.sim.packets, [], "nothing was sent")
        self.assertEqual(os.listdir(session.records), [])

    def test_a_bad_rig_or_point_stops_before_anything_is_sent(self):
        session = PF1Session(self, "claw")
        session.args.arm_serial = " V1"
        with self.assertRaises(record.RecordRefused):
            session.run()
        self.assertEqual(session.sim.packets, [])
        session = PF1Session(self, "elbow")
        bad = dataclasses.replace(pf1.POINTS["elbow"], limit=0.4)
        with mock.patch.dict(pf1.POINTS, {"elbow": bad}), self.assertRaises(SystemExit) as ctx:
            session.run()
        self.assertIn("Nothing was sent to the arm", str(ctx.exception))
        self.assertEqual(session.sim.packets, [])

    def test_no_room_for_a_level_presses_nothing(self):
        """A joint that holds too much of its own weight at the point leaves no level between twice its holding load
        and the top: the run says so and glides home without a close; no limit is written."""
        with mock.patch.object(pf1, "HOLD_LOAD_FACTOR", 20.0):
            session = PF1Session(self, "elbow")
            session.run()
        session.leave()
        doc = session.record()
        self.assertEqual(doc["summary"]["levels_permille"], [])
        self.assertEqual(doc["summary"]["closes"], [])
        self.assertIn("no level", doc["summary"]["refused"])
        self.assertFalse([w for w in session.sim.write_log if w.addr == TORQUE_LIMIT])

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
        """``CLOSES_MAX`` closes, each running to its time limit, every field of the press table at its full range (a
        fixed seed): the raw tables stay at least twice under the record's 5 MiB cap."""
        rng = random.Random(1)
        longest = max(pf1.close_duration(p) for p in pf1.POINTS.values())
        periods = int((pf1.CLOSE_TIME_FACTOR * (longest + 1.0) + pf1.HOLD_S) * 50) + 1
        rows = [[k, "close", round(i / 50 + rng.random() * 1e-3, 3), sid, 1, rng.randint(-32767, 32767),
                 rng.randint(-32767, 32767), rng.randint(-1023, 1023), rng.randint(-32767, 32767) * 6.5,
                 rng.randint(0, 255), rng.randint(0, 255), rng.randint(0, 255), rng.randint(0, 255)]
                for k in range(1, pf1.CLOSES_MAX + 1) for i in range(periods) for sid in (6, 1 + i % 5)]
        self.assertEqual(len(rows[0]), len(pf1.PRESS_HEADER))
        self.assertLessEqual(2 * len(record.csv_gz(pf1.PRESS_HEADER, rows)), record.MAX_RAW_BYTES)
        self.assertLessEqual(pf1.LEVELS_MAX * 2, pf1.CLOSES_MAX)

    def test_the_gate_is_in_the_record_schema(self):
        self.assertIn(pf1.GATE, record.load_schema(record.RECORD_SCHEMA)["properties"]["gate"]["enum"])
        record.preflight(pf1.GATE, os.path.join(_BENCH, "pf1_pinch_force.py"), started_at=STARTED,
                         rig=record.rig(_args(self.tmp, "claw")), parameters={}, notes="")

    def test_the_bench_bus_lets_the_ram_torque_limit_through(self):
        """Register 48 is RAM: ``bench_bus``'s EEPROM fence does not refuse a write to it, and the driver's own goal
        block (41–47) never reaches it."""
        sim = self.simulated_v1()
        arm = self.bench(sim)
        arm.bus.write(3, TORQUE_LIMIT, bytes([0x2C, 0x01]))
        self.assertEqual(sim.servo(3).peek(TORQUE_LIMIT, 2), 300)
        self.assertEqual(arm.fb.REG_TORQUE_LIMIT, TORQUE_LIMIT)
        self.assertGreater(arm.fb.REG_TORQUE_LIMIT, arm.fb.REG_GOAL_SPEED + 1)


if __name__ == "__main__":
    unittest.main()
