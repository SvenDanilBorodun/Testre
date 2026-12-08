# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The arm link's rail against today's V1 driver (spec B, B13 acceptance 1; main spec §8.6, D-B7, M14).

For every message of spec C's fixture ``native/tests/fixtures/rail_messages_v1.json`` (read-only, strictly in
the shape of §8.6) and B's synthetic cases (§12 P25, and a replay beyond two joint limits):

(a) the arm link refuses exactly the messages the driver's own ``_trajectory_cb`` drops, with the code whose
    sentence is the driver's warning, and a refused message changes nothing on the board — no frame is
    sent and a running trajectory goes on as the driver keeps running it;
(b) for every accepted one, at every board cycle offset τ up to max(tᵢ) + 1 s, the goal the soft board
    wrote to the simulated servos equals the driver's ``rad_to_command_tick(clamp(interpolate_trajectory(
    installed, τ)))`` — its ``_write_targets`` on its own installed trajectory, from the same message and
    the same measured pose — within one tick.

Both sides take the fixture's positions as given (revision 7, seam SB3): nothing here recomputes the
fixture or compares its floats bit for bit. The driver's methods run by AST through ``driver_harness``;
the arm link is ``rail.Rail`` on the board client and the soft board (``armlink_rig.RailRig``), on the
injected clock. τ is the board's own offset from the cycle that applied the JUMP (main spec §8.6 point 5).

``Resampling``: the rail's resampled plan is the ported goal function at every 10 ms sample, bit for bit,
found in one sweep (review finding AL-3: it was a search per sample).
"""

from __future__ import annotations

import ast
import json
import math
import os
import random
import sys
import unittest

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
for _p in (os.path.join(_REPO, "native", "devboard"), os.path.join(_REPO, "native", "protocol"),
           os.path.join(_REPO, "native", "armlink"), os.path.join(_REPO, "native", "firmware", "host")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import hostbuild  # noqa: E402
import reference_paths  # noqa: E402
from edubotics_armlink import rail as R  # noqa: E402
from edubotics_boardproto import convert  # noqa: E402
from edubotics_devboard import armlink_rig  # noqa: E402
from edubotics_devboard import driver_harness as dh  # noqa: E402
from edubotics_devboard import feetech_sim as fs  # noqa: E402

FIXTURE = os.path.join(_REPO, "native", "tests", "fixtures", "rail_messages_v1.json")
KEYS = ("producer", "joint_names", "points", "measured_q_at_receipt", "torque_on")
NAMES = list(convert.spec.JOINT_NAMES)
CYCLE_US = 10_000
TAIL_US = 1_000_000                       # parity runs to max(tᵢ) + 1 s
TOLERANCE_TICKS = 1
POSE = [0.1, 0.95, 1.05, -0.4, 0.1, 0.6]  # a measured pose well inside every window
QA = [0.1, 0.9, 1.0, -0.3, 0.2, 0.5]
QB = [0.3, 1.1, 1.2, -0.5, 0.0, 0.7]
QC = [0.2, 1.0, 1.1, -0.4, 0.1, 0.6]


class FixtureError(ValueError):
    pass


def _number(x) -> bool:
    return type(x) in (int, float)


def read_fixture(data) -> list:
    """Spec C's rail messages, strictly in the shape of main spec §8.6 (M14): a non-empty array of objects
    with exactly the five keys, integer ``sec``/``nanosec``, six finite measured values and a boolean
    ``torque_on``. Anything else raises ``FixtureError`` naming the entry — never a skip, never a coercion.
    Returns ``[{name, joint_names, points: [(positions, sec, nanosec)], measured, torque_on}]``."""
    if not isinstance(data, list) or not data:
        raise FixtureError("the top level must be a non-empty array")
    out = []
    for i, entry in enumerate(data):
        def fail(reason, i=i):
            raise FixtureError(f"entry {i}: {reason}")
        if not isinstance(entry, dict):
            fail("not an object")
        if set(entry) != set(KEYS):
            fail(f"keys {sorted(entry)} are not exactly {sorted(KEYS)}")
        if not isinstance(entry["producer"], str) or not entry["producer"]:
            fail("producer is not a non-empty string")
        names = entry["joint_names"]
        if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
            fail("joint_names is not an array of strings")
        measured = entry["measured_q_at_receipt"]
        if (not isinstance(measured, list) or len(measured) != 6
                or not all(_number(v) and math.isfinite(v) for v in measured)):
            fail("measured_q_at_receipt is not six finite numbers")
        if type(entry["torque_on"]) is not bool:
            fail("torque_on is not a JSON boolean")
        if not isinstance(entry["points"], list):
            fail("points is not an array")
        points = []
        for j, point in enumerate(entry["points"]):
            if not isinstance(point, dict) or set(point) != {"positions", "time_from_start"}:
                fail(f"point {j} does not have exactly positions and time_from_start")
            if not isinstance(point["positions"], list) or not all(_number(v) for v in point["positions"]):
                fail(f"point {j}: positions is not an array of numbers")
            tfs = point["time_from_start"]
            if not isinstance(tfs, dict) or set(tfs) != {"sec", "nanosec"}:
                fail(f"point {j}: time_from_start is not exactly sec and nanosec")
            if type(tfs["sec"]) is not int or type(tfs["nanosec"]) is not int:
                fail(f"point {j}: sec and nanosec must be integers")
            if tfs["sec"] < 0 or not 0 <= tfs["nanosec"] < 10 ** 9:
                fail(f"point {j}: sec < 0 or nanosec outside [0, 10^9)")
            points.append((list(point["positions"]), tfs["sec"], tfs["nanosec"]))
        out.append({"name": f"fixture {i} {entry['producer']}", "joint_names": list(names), "points": points,
                    "measured": list(measured), "torque_on": entry["torque_on"]})
    return out


def load_fixture(test: unittest.TestCase):
    if not os.path.isfile(FIXTURE):
        if os.environ.get("GITHUB_ACTIONS") == "true":
            test.fail("spec C's rail fixture native/tests/fixtures/rail_messages_v1.json is missing")
        test.skipTest("spec C's rail fixture is not in this checkout (C4-0R)")
    with open(FIXTURE, encoding="utf-8") as fh:
        return read_fixture(json.load(fh))


def _st(seconds: float):
    """``(sec, nanosec)`` of a time, as ``builtin_interfaces/Duration`` carries it (sec may be negative)."""
    if not math.isfinite(seconds):
        return seconds, 0
    sec = math.floor(seconds)
    return sec, round((seconds - sec) * 1e9)


def case(name, joint_names, timed, measured=POSE):
    return {"name": name, "joint_names": list(joint_names),
            "points": [(list(pos), *_st(t)) for pos, t in timed], "measured": list(measured), "torque_on": True}


def replay_beyond_limits():
    """A 25 fps replay chunk at 4.25 rad/s (under the servos' 4.36 rad/s cap) whose joint 2 rises 0.2 rad past
    its 3.1416 limit mid-chunk and comes back — crossing the command band's edge (tick 3967) mid-segment both
    ways — and whose joint 4 crosses its −1.9198 limit outward and back mid-segment (§12 P10: a waypoint-only
    clamp is off by up to 157 ticks on such segments; here by tens)."""
    timed = []
    for i in range(30):
        j2 = max(2.5, 3.3416 - 0.17 * abs(i - 14))               # 2.5 … 3.3416 at i = 14 … 2.5
        j4 = max(-2.25, -1.55 - 0.17 * i) if i <= 8 else min(-0.3, -2.25 + 0.17 * (i - 8))
        timed.append(([0.2, j2, 1.0, j4, 0.1, 0.4], (i + 1) * 0.04))
    return case("replay beyond two joint limits", NAMES, timed, measured=[0.2, 2.5, 1.0, -1.55, 0.1, 0.4])


DECREASING = case("decreasing times", ["joint1"], [([0.2], 0.3), ([0.3], 0.1), ([0.4], 0.5)])


def synthetic_cases():
    """B's 13 cases of §12 P25 and the replay beyond the limits."""
    nan = float("nan")
    return [
        case("first point after zero", NAMES, [(QA, 0.5), (QB, 1.0)]),
        case("single point at 1.5/fps", NAMES, [(QB, 1.5 / 30)]),
        case("t0 = 0", NAMES, [(QA, 0.0), (QB, 0.5)]),
        case("t0 < 0", ["joint1"], [([0.2], -0.5), ([0.3], 0.5)]),
        case("equal times", NAMES, [(QA, 0.2), (QB, 0.2), (QC, 0.5)]),
        DECREASING,
        case("NaN position", NAMES, [(QA, 0.1), ([0.1, nan, 1.0, -0.3, 0.2, 0.5], 0.2)]),
        case("NaN time", NAMES, [(QA, 0.1), (QB, nan)]),
        case("empty", NAMES, []),
        case("unknown names only", ["shoulder", "elbow"], [([0.5, 0.5], 0.3)]),
        case("OMX names", ["joint1", "joint2", "joint3", "joint4", "gripper_joint_1"],
             [([0.3, 1.1, 1.2, -0.5, -0.4], 0.4)]),
        case("positions shorter than names", NAMES, [([0.3, 1.1, 1.2, -0.5], 0.4)]),
        case("a reordered subset", ["joint3", "joint1"], [([1.2, 0.3], 0.4), ([1.3, 0.2], 0.8)]),
        replay_beyond_limits(),
    ]


def running_case(measured):
    """A slow glide from ``measured`` that is running when a refused message arrives."""
    return case("running glide", NAMES, [(measured, 0.0), ([0.4, 1.25, 1.35, -0.7, 0.4, 0.9], 1.6)],
                measured=measured)


def rail_points(c):
    return armlink_rig.rail_message(c["points"])


class Driver(armlink_rig.DriverRail):
    def receive(self, c) -> str:
        return super().receive(c["joint_names"], c["points"])


class ParityCase(unittest.TestCase):
    def setUp(self):
        if hostbuild.compiler() is None:
            self.skipTest("no C compiler")

    def rig(self, measured, torque_on):
        rig = armlink_rig.RailRig(measured, torque_on=torque_on)
        self.addCleanup(rig.close)
        return rig

    def start(self, rig, c):
        """Submit ``c`` and run until its JUMP is answered; its board base."""
        pending = rig.rail.submit(c["joint_names"], rail_points(c))
        self.assertTrue(rig.run_until(lambda: pending.done), "the JUMP is never answered")
        self.assertEqual(pending.result.code, "ok", c["name"])
        return rig.base_of(pending)

    def assert_goals(self, rig, driver, base, until_us, label):
        """Every cycle from ``base`` to ``base + until_us``: the written goal equals the driver's within 1 tick."""
        rig.run_until(lambda: rig.states[-1].fields["board_us"] >= base + until_us + CYCLE_US, limit_s=1e4)
        writes = rig.goal_writes()
        checked = 0
        for received in rig.states:
            board_us = received.fields["board_us"]
            if not base <= board_us <= base + until_us:
                continue
            tau = board_us - base
            written = rig.goal_at(board_us + CYCLE_US // 2, writes)
            expected = driver.goal(tau)
            diffs = [abs(a - b) for a, b in zip(written, expected)]
            self.assertLessEqual(max(diffs), TOLERANCE_TICKS,
                                 f"{label}: tau {tau} µs: board {written}, driver {expected}")
            checked += 1
        self.assertGreaterEqual(checked, until_us // CYCLE_US, f"{label}: cycles missing")

    def assert_parity(self, c):
        """Acceptance 1 (a) and (b) for one message; its code."""
        driver = Driver(c["measured"], c["torque_on"])
        code = driver.receive(c)
        if code != "ok":
            self.assert_refused(c, code)
            return code
        # the arm link installs exactly what the driver installs, times bit for bit (t = sec + nanosec·1e-9)
        accepted = R.accept(c["joint_names"], rail_points(c), measured=c["measured"], torque_on=c["torque_on"],
                            bus_fault=False)
        self.assertEqual(accepted, R.Accepted("ok", driver.installed), c["name"])
        # (b) the board's goal stream is the driver's
        rig = self.rig(c["measured"], c["torque_on"])
        base = self.start(rig, c)
        last = max(t for _q, t in driver.installed)
        self.assert_goals(rig, driver, base, max(0, int(last * 1e6)) + TAIL_US, c["name"])
        return code

    def assert_refused(self, c, code):
        """(a) the arm link answers the driver's code and sends nothing; with the torque on, a trajectory
        running at the time goes on exactly as the driver keeps running it."""
        rig = self.rig(c["measured"], c["torque_on"])
        running = None
        if c["torque_on"]:
            glide = running_case(c["measured"])
            running = Driver(c["measured"], True)
            self.assertEqual(running.receive(glide), "ok")
            run_base = self.start(rig, glide)
            rig.run_for(0.3)
            self.assertEqual(running.receive(c), code)
        mark = len(rig.sb.host_frames)
        pending = rig.rail.submit(c["joint_names"], rail_points(c))
        self.assertTrue(pending.done, c["name"])
        self.assertEqual(pending.result.code, code, c["name"])
        rig.run_for(0.2)
        self.assertEqual(rig.traj_frames_sent(mark), [], f"{c['name']}: a refused message reached the board")
        if running is not None:
            last = max(t for _q, t in running.installed)
            self.assert_goals(rig, running, run_base, int(last * 1e6) + TAIL_US, c["name"] + " (running)")


class DriverParity(ParityCase):
    def test_every_fixture_message(self):
        entries = load_fixture(self)
        for c in entries:
            with self.subTest(c["name"]):
                code = self.assert_parity(c)
                self.assertEqual(code, "ok" if c["torque_on"] else "torque_off")

    def test_every_synthetic_case(self):
        for c in synthetic_cases():
            with self.subTest(c["name"]):
                self.assert_parity(c)

    def test_replay_beyond_limits_within_one_tick(self):
        # §12 P10: a waypoint-only clamp is off by up to 157 ticks on a segment that crosses a limit.
        c = replay_beyond_limits()
        self.assertEqual(self.assert_parity(c), "ok")
        crossing = [p for p, _s, _n in c["points"] if p[1] > 3.1416 or p[3] < -1.9198]
        self.assertTrue(crossing, "the case must leave both limits")

    def test_decreasing_times_follow_the_driver(self):
        # §12 P25: points (0.2, 0.3 s), (0.3, 0.1 s), (0.4, 0.5 s) — the driver's goals at τ = 0.1, 0.3, 0.4,
        # 0.5 s are 0.2, 0.2, 0.375, 0.4 rad on joint 1; a strictly-increasing-only client would refuse or
        # reorder it.
        driver = Driver(DECREASING["measured"], True)
        self.assertEqual(driver.receive(DECREASING), "ok")
        rig = self.rig(DECREASING["measured"], True)
        pending = rig.rail.submit(DECREASING["joint_names"], rail_points(DECREASING))
        self.assertTrue(rig.run_until(lambda: pending.done))
        self.assertEqual(pending.result.code, "ok")
        base = rig.base_of(pending)
        rig.run_until(lambda: rig.states[-1].fields["board_us"] >= base + 600_000)
        writes = rig.goal_writes()
        for tau_ms, rad in ((100, 0.2), (300, 0.2), (400, 0.375), (500, 0.4)):
            with self.subTest(tau_ms=tau_ms):
                state = next(s for s in rig.states if s.fields["board_us"] == base + tau_ms * 1000)
                written = rig.goal_at(state.fields["board_us"] + CYCLE_US // 2, writes)
                self.assertEqual(written[0], convert.rad_to_command_tick(rad, 1))
                self.assertEqual(written, driver.goal(tau_ms * 1000))

    def test_fixture_shape_is_strict(self):
        entries = load_fixture(self)
        self.assertTrue(entries)
        with open(FIXTURE, encoding="utf-8") as fh:
            good = json.load(fh)
        first = good[0]

        def with_first(change):
            entry = json.loads(json.dumps(first))
            change(entry)
            return [entry] + good[1:]

        deviations = {
            "an object at the top level": {"messages": good},
            "an empty array": [],
            "a sixth key": with_first(lambda e: e.__setitem__("provenance", "inline")),
            "a missing torque_on": with_first(lambda e: e.pop("torque_on")),
            "float seconds": with_first(lambda e: e["points"][0]["time_from_start"].__setitem__("sec", 0.0)),
            "nanosec = 10^9": with_first(lambda e: e["points"][0]["time_from_start"].__setitem__(
                "nanosec", 10 ** 9)),
            "five measured values": with_first(lambda e: e["measured_q_at_receipt"].pop()),
            "torque_on = 1": with_first(lambda e: e.__setitem__("torque_on", 1)),
            "a non-finite measured value": with_first(lambda e: e["measured_q_at_receipt"].__setitem__(
                0, float("nan"))),
            "an extra key in a point": with_first(lambda e: e["points"][0].__setitem__("velocities", [])),
        }
        for reason, data in deviations.items():
            with self.subTest(reason):
                with self.assertRaises(FixtureError) as caught:
                    read_fixture(data)
                if isinstance(data, list) and data:
                    self.assertIn("entry 0", str(caught.exception))

    def test_fixture_covers_the_parity_kinds(self):
        entries = load_fixture(self)
        self.assertTrue(any(len(c["points"]) > 60 for c in entries), "no message over 60 points (APPEND)")
        self.assertTrue(any(len(c["points"]) == 1 for c in entries), "no single-point message")
        self.assertTrue(any(c["torque_on"] is False for c in entries), "no message received with torque off")


def sampled(installed) -> list:
    """The goal function at τ = k·10 ms, one search per sample: what ``rail.resample`` answered before AL-3."""
    last = max(1, math.ceil(max(t for _q, t in installed) * convert.US_PER_S / CYCLE_US) + 1)
    return [(k * CYCLE_US, R.interpolate_trajectory(installed, k * CYCLE_US / convert.US_PER_S))
            for k in range(last + 1)]


def bits(plan) -> list:
    return [(t, [float(x).hex() for x in q]) for t, q in plan]


class Counted(list):
    """A list that counts how often its items are read."""

    def __init__(self, items):
        super().__init__(items)
        self.reads = 0

    def __getitem__(self, i):
        self.reads += 1
        return super().__getitem__(i)

    def __iter__(self):
        for item in super().__iter__():
            self.reads += 1
            yield item


def random_message(rng):
    """Installed points ``[(q, t)]`` with every kind of time the rail resamples: equal and decreasing pairs, a
    negative first time, points closer than one cycle."""
    t, out = rng.choice((-0.3, 0.0, 0.004, 0.5)), []
    for _ in range(rng.randint(1, 80)):
        out.append(([rng.uniform(-1.5, 1.5) for _j in range(6)], t))
        t += rng.choice((0.0, 0.0001, 0.004, 0.01, 0.033, 0.04, 0.2, -0.05, -0.3))
    return out


class Resampling(unittest.TestCase):
    def test_bit_equal_on_the_fixture_and_the_synthetic_set(self):
        cases = [c for c in load_fixture(self)] + synthetic_cases()
        checked = 0
        for c in cases:
            accepted = R.accept(c["joint_names"], rail_points(c), measured=c["measured"], torque_on=True,
                                bus_fault=False)
            if accepted.code != "ok":
                continue
            with self.subTest(c["name"]):
                self.assertEqual(bits(R.resample(accepted.installed)), bits(sampled(accepted.installed)))
                checked += 1
        self.assertGreater(checked, 20)

    def test_bit_equal_on_random_messages(self):
        rng = random.Random(3)
        for n in range(400):
            installed = random_message(rng)
            with self.subTest(n):
                self.assertEqual(bits(R.resample(installed)), bits(sampled(installed)))

    def test_the_work_grows_with_points_plus_samples(self):
        # 1 000 points over 40 s, resampled for an equal pair (and, second, for one going back after 500 points
        # crowded into the first 50 ms): about 4 000 samples. A search per sample reads the list about two
        # million times; one sweep a few times per point and per sample.
        increasing = [([0.1 * (i % 7)] * 6, i * 0.04) for i in range(1000)]
        increasing[1] = (increasing[1][0], 0.0)
        going_back = [([0.1 * (i % 7)] * 6, 0.0001 * i if i < 500 else 0.05 + 0.08 * (i - 500)) for i in range(1000)]
        going_back[600] = (going_back[600][0], going_back[599][1] - 0.02)
        for name, timed in (("increasing", increasing), ("going back", going_back)):
            with self.subTest(name):
                installed = Counted(timed)
                plan = R.resample(installed)
                self.assertEqual(bits(plan), bits(sampled(timed)))
                self.assertGreater(len(plan), 3990)
                self.assertLessEqual(installed.reads, 6 * (len(installed) + len(plan)))


def _function(source: str, name: str, cls: str = None) -> ast.FunctionDef:
    tree = ast.parse(source)
    scope = tree.body
    if cls is not None:
        scope = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == cls).body
    return next(n for n in scope if isinstance(n, ast.FunctionDef) and n.name == name)


def _code_dump(fn: ast.FunctionDef) -> str:
    """The function's signature and body, its docstring left out."""
    body = fn.body
    if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) \
            and isinstance(body[0].value.value, str):
        body = body[1:]
    return ast.dump(fn.args) + ast.dump(fn.returns) + "".join(ast.dump(s) for s in body)


class PortedFunctionsAreTheDriversOwn(unittest.TestCase):
    """The ported goal function and tick map are AST-equal to the driver's (docstrings aside)."""

    def setUp(self):
        with open(reference_paths.abspath(reference_paths.DRIVER_NODE), encoding="utf-8") as fh:
            self.driver = fh.read()

    def _own(self, module):
        with open(module.__file__, encoding="utf-8") as fh:
            return fh.read()

    def test_interpolate_trajectory(self):
        self.assertEqual(_code_dump(_function(self._own(R), "interpolate_trajectory")),
                         _code_dump(_function(self.driver, "interpolate_trajectory")))

    def test_the_tick_map(self):
        for name in ("rad_to_tick", "tick_to_rad", "rad_to_command_tick"):
            with self.subTest(name):
                self.assertEqual(_code_dump(_function(self._own(convert), name)),
                                 _code_dump(_function(self.driver, name)))

    def test_the_constants_it_reads(self):
        driver = dh.DriverHarness(fs.SimClock()).ns
        for name in ("TICKS_PER_REV", "CENTER_TICK", "RAD_PER_TICK", "GOAL_EDGE_MARGIN_TICKS", "JOINT_LIMITS_RAD",
                     "JOINT_SIGNS"):
            with self.subTest(name):
                self.assertEqual(getattr(convert, name), driver[name])
        for name in ("JOINT_NAMES", "HOME_JOINTS_RAD", "GRIPPER_OPEN_RAD"):
            with self.subTest(name):
                self.assertEqual(getattr(R, name), driver[name])


if __name__ == "__main__":
    unittest.main()
