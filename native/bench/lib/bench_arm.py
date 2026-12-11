# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The bench arm (spec B, B02): today's V1 driver, composed from its own code, on the plain adapter.

``BenchArm`` binds the driver's ``FeetechArmNode`` methods (loaded by ``driver_ast``, never re-typed) onto
``BenchNode``, a stand-in carrying exactly the attributes they touch (the ``_TorqueStubNode`` pattern of
the driver's own deps-free unit test), so the bench behaves like the product:

- ``probe()`` is the driver's ``probe_bus``;
- ``energise()`` is ``set_torque(True)``: the read, the edge guard, the seed, ``Torque_Enable`` 1 and the
  post-energise verify — byte for byte (``test_native_bench_arm.py::EnergiseMatchesDriver``);
- ``glide_home()`` is ``run_home``'s glide: the re-read, on the camera tower the pull-in re-read, the floor
  check (``boot_home_floor_decision``), on the tower the tower check (``boot_home_tower_decision`` under
  ``tower_v1``), ``build_boot_home``, then the write loop at ``LOOP_HZ`` (``interpolate_trajectory`` →
  ``_write_targets``, which clamps through ``rad_to_command_tick``);
- ``glide_to()`` drives another pose the way a Roboter-Studio program reaches it (``quintic_leg``: the server's
  ``build_segment``, 30 Hz quintic with its velocity floor), judged first by the driver's own box model
  (``feetech_geometry.swept_lowest_z`` with the driver's floor tolerance) and, on the tower, its tower check
  (``feetech_geometry.tower_glide_decision`` with the driver's windows) — the checks ``run_home`` applies to
  HOME, applied to the bench's target;
- ``run()`` / ``hold()`` is the driver's read tick (``_read_tick``, unchanged) and one iteration of its write
  loop per period, on one thread, on the injected clock. That iteration (``write_step``) is the one re-typed
  piece: ``_write_loop`` cannot run one period at a time, so its body is mirrored and held byte-equal to the
  loop itself by ``test_native_bench_arm.py::WriteStepIsTheDriversWriteLoop``;
- ``torque_off()`` is the driver's shutdown: the trajectory dropped first, then ``set_torque(False)``.

A ``BenchArm`` is a context manager: leaving it any way — normally, by an exception, by Ctrl+C, by SIGTERM
(``protect``) — switches the torque off; a torque-off that fails says, in the terminal, to switch off the
12 V supply. Nothing here moves the arm except ``glide_home``/``glide_to``, and nothing writes the EEPROM.
"""

from __future__ import annotations

import atexit
import signal
import sys
import threading
import time as _real_time
from dataclasses import dataclass

from . import driver_ast

# The server's build_segment (workflow/trajectory_builder.py): 30 Hz points, a quintic blend, the duration
# stretched until no joint's peak exceeds 0.6 × 4.8 rad/s (peak = 15/8 × |Δq| / T). Held equal to it by
# test_native_bench_arm.py::QuinticLegIsBuildSegment.
SEGMENT_FPS = 30
JOINT_VELOCITY_LIMIT_RAD_S = 4.8
VELOCITY_SAFETY_FRACTION = 0.6
QUINTIC_PEAK_VELOCITY_FACTOR = 15.0 / 8.0
# Bench poses (radians: five arm joints, then the claw; open 0.90, closed 0.05). The observation pose is the
# camera tower's contract value (scene_fixture.ARM_V1['observe_joints_rad']); the hovers are the smooth-motion
# research's (sim/program_path2.py: the V1 solver's pose 75 mm above the mat, roll 0) at r 0.34 m azimuth −30°
# (the zone's outer edge) and at r 0.156 m azimuth ±75°. test_native_bench_scripts.py holds them to their sources.
HOME_ARM_RAD = (0.0, 0.64, 0.64, 0.0, 0.0)
OBSERVATION_ARM_RAD = (0.0, 0.10, 2.20, -1.61, 0.0)
FAR_REACH_ARM_RAD = (0.5236, 2.2817, 2.5542, -1.8433, 0.0)
HOVER_LEFT_ARM_RAD = (-1.309, 0.9381, 0.9944, -1.6271, 0.0)
HOVER_RIGHT_ARM_RAD = (1.309, 0.9381, 0.9944, -1.6271, 0.0)
CLAW_OPEN_RAD, CLAW_CLOSED_RAD = 0.90, 0.05
LIMP_AT_END = ("The torque goes off next and the arm falls limp where it stands (from HOME: forward). Support it "
               "or clear its way, then press Enter ")
TORQUE_OFF_FAILED = ("TORQUE-OFF FAILED: the arm may still be energised and can move. "
                     "Switch off the arm's 12 V supply now, before touching it.")


@dataclass(frozen=True)
class Probe:
    ok: bool
    message: str
    notes: tuple


@dataclass(frozen=True)
class Energise:
    ok: bool
    kind: str | None       # the driver's refusal kind: "read", "edge", "wrongway"; None on success
    message: str | None    # the driver's German sentence for it


@dataclass(frozen=True)
class Glide:
    ok: bool
    message: str           # the driver's German refusal ('' when the glide ran)
    start: tuple | None    # the reading the checks judged
    floor_depth_m: float | None
    tower: tuple | None    # (verdict, margin_m, part) on the tower, else None


def quintic_blend(s):
    s = max(0.0, min(1.0, s))
    return 10 * s ** 3 - 15 * s ** 4 + 6 * s ** 5


def quintic_leg(q_start, q_end, duration_s, fps=SEGMENT_FPS, velocity_limit=JOINT_VELOCITY_LIMIT_RAD_S):
    """``[(q, t)]``: the server's ``build_segment`` — the first point at ``t = dt``, a quintic blend, the
    duration stretched by the velocity floor (never shortened)."""
    if len(q_start) != len(q_end):
        raise ValueError("q_start and q_end must have the same length")
    if duration_s <= 0:
        duration_s = 1.0 / fps
    delta = [float(b) - float(a) for a, b in zip(q_start, q_end)]
    max_delta = max((abs(d) for d in delta), default=0.0)
    if max_delta > 0.0:
        duration_s = max(duration_s, max_delta * QUINTIC_PEAK_VELOCITY_FACTOR
                         / (VELOCITY_SAFETY_FRACTION * velocity_limit))
    n = max(1, int(round(duration_s * fps)))
    dt = duration_s / n
    out = []
    for i in range(1, n + 1):
        blend = quintic_blend(i / n)
        out.append(([float(a) + d * blend for a, d in zip(q_start, delta)], i * dt))
    return out


class _Logger:
    def __init__(self, node):
        self._node = node

    def error(self, text):
        self._node.errors.append(text)
        self._node.say(text)

    def warning(self, text):
        self._node.warnings.append(text)
        self._node.say(text)

    def info(self, text):
        self._node.infos.append(text)


class _Clock:
    def __init__(self, time_module):
        self._time = time_module

    def now(self):
        stamp = self._time.monotonic()
        return type("Stamp", (), {"to_msg": staticmethod(lambda: stamp)})()


class _Publisher:
    """``/joint_states``: keeps nothing; hands each message to the bench's hook."""

    def __init__(self, node):
        self._node = node

    def publish(self, msg):
        hook = self._node.on_joint_state
        if hook is not None:
            hook(msg)


class BenchNode:
    """The attributes of ``FeetechArmNode`` its extracted methods read and write (no rclpy, no threads of
    its own). The methods themselves are the driver's, bound per bench arm."""

    def __init__(self, bus, time_module, say):
        self._bus = bus
        self._bus_lock = threading.Lock()
        self._stop = threading.Event()
        self._torque_on = False
        self._torque_refusal = None
        self._last_positions = None
        self._traj_lock = threading.Lock()
        self._traj_points = []
        self._traj_start = 0.0
        self._traj_gen = 0
        self._error_log_last = {}
        self._read_fail_since = None
        self._bus_fault = False
        self._limp_log_last = 0.0
        self._fault_log_last = 0.0
        self.errors, self.warnings, self.infos = [], [], []
        self.say = say
        self.on_joint_state = None
        self._logger = _Logger(self)
        self._clock = _Clock(time_module)
        self._joint_pub = _Publisher(self)

    def get_logger(self):
        return self._logger

    def get_clock(self):
        return self._clock


class BenchArm:
    """Today's V1 driver on the bench's bus (see the module docstring)."""

    def __init__(self, bus, *, time_module=None, tower_kit=False, say=print):
        self.bus = bus
        self.fb = bus.fb
        self.time = _real_time if time_module is None else time_module
        self.driver = d = driver_ast.load_driver(self.fb, self.time)
        self.geometry = driver_ast.load_geometry()
        self.tower_kit = bool(tower_kit)
        self.tower_env = {d["SCENE_PROFILE_ENV"]: d["scene_split"].PROFILE_TOWER} if tower_kit else {}
        node_type = type("BenchDriverNode", (BenchNode,),
                         {name: d[name] for name in driver_ast.METHODS if name != "probe_bus"})
        self.node = node_type(bus, self.time, say)
        self.period_s = 1.0 / d["LOOP_HZ"]
        self.closed = False

    # ── the driver's steps ──────────────────────────────────────────────────
    def probe(self) -> Probe:
        notes = []
        logger = type("Notes", (), {"warning": staticmethod(notes.append)})()
        with self.node._bus_lock:
            ok, message = self.driver["probe_bus"](self.bus, logger=logger)
        return Probe(ok, message, tuple(notes))

    def energise(self) -> Energise:
        ok = self.node.set_torque(True)
        refusal = self.node._torque_refusal
        return Energise(bool(ok), None if refusal is None else refusal[0], None if refusal is None else refusal[1])

    def torque_off(self) -> bool:
        """The driver's shutdown order: the trajectory dropped first, then ``set_torque(False)``."""
        self.node._replace_trajectory([])
        return bool(self.node.set_torque(False))

    def read_positions(self):
        """One fresh reading of the six joints (radians), or None."""
        return self.node._read_positions_once()

    def health(self, sid):
        with self.node._bus_lock:
            return self.bus.health(sid)

    # ── motion ──────────────────────────────────────────────────────────────
    def glide_home(self, on_tick=None) -> Glide:
        """``run_home``'s glide on an energised arm; refused (the arm stays torqued where it stands) by the
        driver's floor check and, on the tower, its tower check. ``on_tick`` as in ``run``."""
        d, node = self.driver, self.node
        if not node._torque_on:
            return Glide(False, "energise first", None, None, None)
        current = node._read_positions_once()
        if current is None:
            return Glide(False, "[FEHLER] Die aktuelle Armstellung konnte nicht gelesen werden — die "
                                "Grundstellungs-Fahrt entfällt.", None, None, None)
        if self.tower_kit:
            current = node._reading_after_pull_in(current)
        ok, depth = d["boot_home_floor_decision"](current)
        if not ok:
            return Glide(False, d["BOOT_HOME_FLOOR_REFUSAL_DE"], tuple(current), depth, None)
        ok, message, judged = d["boot_home_tower_decision"](current, env=self.tower_env)
        if not ok:
            return Glide(False, message, tuple(current), depth, judged)
        self._execute(d["build_boot_home"](current), on_tick)
        return Glide(True, "", tuple(current), depth, judged)

    def glide_to(self, target, duration_s, on_tick=None) -> Glide:
        """A program-like move to ``target`` (five arm joints and the claw), judged first by the driver's
        box model and, on the tower, its tower check; refused, nothing moves. ``on_tick`` as in ``run``."""
        d, node, fg = self.driver, self.node, self.geometry
        if not node._torque_on:
            return Glide(False, "energise first", None, None, None)
        current = node._read_positions_once()
        if current is None:
            return Glide(False, "no reading of the arm", None, None, None)
        n = d["N_ARM_JOINTS"]
        target = [float(v) for v in target]
        depth = fg.swept_lowest_z(list(current)[:n], target[:n], fg.V1)
        tol = d["BOOT_HOME_FLOOR_TOL_M"]
        if tol > 0.0 and depth is not None and depth < -tol:
            return Glide(False, d["BOOT_HOME_FLOOR_REFUSAL_DE"], tuple(current), depth, None)
        judged = None
        if self.tower_kit:
            judged = fg.tower_glide_decision(list(current)[:n + 1], target[:n + 1], d["ARM_PROFILE"],
                                             d["TOWER_WINDOW_RAD"])
            if judged[0] != fg.TOWER_CLEAR:
                message = (d["TOWER_GLIDE_REFUSAL_DE"] if judged[0] == fg.TOWER_REFUSED
                           else d["TOWER_GLIDE_UNJUDGEABLE_DE"])
                return Glide(False, message, tuple(current), depth, judged)
        self._execute(quintic_leg(list(current)[:n + 1], target[:n + 1], duration_s), on_tick)
        return Glide(True, "", tuple(current), depth, judged)

    def _execute(self, points, on_tick=None):
        """Put ``points`` on the rail (the single writer ``_replace_trajectory``) and run the loop until the
        write loop drops the finished trajectory (one second after its end, like the driver)."""
        self.node._replace_trajectory(points, self.time.monotonic())
        self.run(points[-1][1] + 2.0, on_tick=on_tick, until_idle=True)

    # ── the loops ───────────────────────────────────────────────────────────
    def write_step(self):
        """One iteration of the driver's write loop (the body of ``FeetechArmNode._write_loop``; held equal to
        the loop itself by ``test_native_bench_arm.py::WriteStepIsTheDriversWriteLoop``)."""
        node, t = self.node, self.time
        target = None
        with node._traj_lock:
            if node._traj_points:
                target = self.driver["interpolate_trajectory"](node._traj_points, t.monotonic() - node._traj_start)
                if t.monotonic() - node._traj_start > node._traj_points[-1][1] + 1.0:
                    node._traj_points = []
        if target is not None and node._torque_on and not node._bus_fault:
            node._write_targets(target)

    def run(self, seconds, on_tick=None, until_idle=False):
        """The driver's read tick and one write-loop iteration every ``1 / LOOP_HZ``, for ``seconds`` (or, with
        ``until_idle``, until the rail is empty). ``on_tick(arm, k, t_s)`` after each period's bus work."""
        t0 = self.time.monotonic()
        k = 0
        while self.time.monotonic() - t0 < seconds:
            self.node._read_tick()
            self.write_step()
            if on_tick is not None:
                on_tick(self, k, self.time.monotonic() - t0)
            if until_idle and not self.node._traj_points:
                return
            k += 1
            self.time.sleep(max(0.0, t0 + k * self.period_s - self.time.monotonic()))

    def hold(self, seconds, on_tick=None):
        """The arm held where its last goal put it (no writes): the driver's read loop only."""
        self.run(seconds, on_tick=on_tick)

    # ── leaving ─────────────────────────────────────────────────────────────
    def close(self):
        """Torque off (the driver's order), then the port. Idempotent; a failed torque-off is said loudly."""
        if self.closed:
            return
        self.closed = True
        try:
            ok = self.torque_off()
        except Exception:  # noqa: BLE001 - the one message that matters follows
            ok = False
        if not ok:
            print(TORQUE_OFF_FAILED, file=sys.stderr, flush=True)
        self.bus.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False


def protect(arm):
    """Torque off on every exit path of a bench process: SIGTERM (and SIGBREAK on Windows) become
    KeyboardInterrupt, so the ``with`` block's exit runs; ``atexit`` covers an interpreter that ends otherwise."""
    def _interrupt(_signum, _frame):
        raise KeyboardInterrupt

    for name in ("SIGTERM", "SIGBREAK"):
        sig = getattr(signal, name, None)
        if sig is not None:
            signal.signal(sig, _interrupt)
    atexit.register(arm.close)
    return arm


class OperatorLines:
    """What the operator types while a run goes on (a meter reading, a plug event), each line with the run
    time it arrived at: read from stdin on a thread of its own, so the run never waits for the keyboard.
    ``drain()`` takes the lines that arrived so far. A test hands ``ScriptedLines`` instead."""

    def __init__(self, stream=None, clock=_real_time.monotonic):
        self._clock = clock
        self._t0 = clock()
        self._lines = []
        self._lock = threading.Lock()
        thread = threading.Thread(target=self._read, args=(stream or sys.stdin,), name="bench-operator",
                                  daemon=True)
        thread.start()

    def _read(self, stream):
        for line in stream:
            with self._lock:
                self._lines.append((round(self._clock() - self._t0, 3), line.strip()))

    def drain(self):
        with self._lock:
            out, self._lines = self._lines, []
        return out


class ScriptedLines:
    """``OperatorLines`` for a test: ``drain()`` hands out one prepared batch per call."""

    def __init__(self, batches=()):
        self._batches = list(batches)

    def drain(self):
        return self._batches.pop(0) if self._batches else []
