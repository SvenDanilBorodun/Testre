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
  ``_write_targets``, which clamps through ``rad_to_command_tick``). The bench adds two things before every
  glide: the start reading is read again while a reply is missing (``GLIDE_READ_ATTEMPTS``), and no glide starts
  while a servo reads ``Torque_Enable`` other than 1 (``unpowered``: a servo that reset);
- ``glide_to()`` drives another pose along the path a Roboter-Studio program's leg takes (``quintic_leg``: the
  server's ``build_segment``, 30 Hz quintic with its velocity floor) but installs the whole leg at once, where
  the product sends it in ~1 s chunks, each replacing the last; judged first by the driver's own box model
  (``feetech_geometry.swept_lowest_z`` with the driver's floor tolerance) and, on the tower, its tower check
  (``feetech_geometry.tower_glide_decision`` with the driver's windows) — the checks ``run_home`` applies to
  HOME, applied to the bench's target; asked (``from_held``), the leg begins at the goals the servos hold;
- ``run()`` / ``hold()`` is the driver's read tick (``_read_tick``, unchanged) and one iteration of its write
  loop per period, on one thread, on the injected clock. That iteration (``write_step``) is the one re-typed
  piece: ``_write_loop`` cannot run one period at a time, so its body is mirrored and held byte-equal to the
  loop itself by ``test_native_bench_arm.py::WriteStepIsTheDriversWriteLoop``; a stall of the one thread never
  makes the goal jump (``run``);
- ``torque_off()`` is the driver's shutdown: the trajectory dropped first, then ``set_torque(False)``.

A ``BenchArm`` is a context manager: leaving it any way — normally, by an exception, by Ctrl+C, by SIGTERM
(``protect``) — switches the torque off; a torque-off that fails or is interrupted is tried once more, and one
that still fails says, in the terminal, to switch off the 12 V supply. The one exception is a script that keeps
every torque-off to itself (``leave_energised``: a held pose where a torque-off would drop the arm; RG-H1's whole
session): leaving then closes the port, sends no torque-off and, while the arm is energised, says so — until the
operator answers ``LIMP_AT_END`` (``write_then_release``, ``release_at_close``). Closing the console window is not
covered: Windows ends the process within moments, before a torque-off can be relied on. Nothing here moves the
arm except ``glide_home``/``glide_to``, and nothing writes the EEPROM. ``OperatorLines`` is a bench process's
one reader of the keyboard.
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
TORQUE_OFF_ATTEMPTS = 2             # a failed or interrupted torque-off is tried once more
# A glide's start reading (positions, Torque_Enable) is read up to this often: one dropped CDC-ACM reply is a normal
# event (the driver's POST_ENERGISE_READ_ATTEMPTS), and three attempts ride out twice the one drop measured.
GLIDE_READ_ATTEMPTS = 3
# A glide's start is two consecutive readings agreeing within this on every joint: the reply checksum is one byte, so
# a corrupted value can pass it, and a leg started from it steps the servo by the corruption (verifier finding RVQ-8).
# Two reads of an arm at rest differ by a tick of encoder noise; a joint the torque-on is still pulling in moves at the
# driver's seed speed (SEED_SPEED_STEPS, 200 steps/s), 2 ticks in a generous 10 ms between two reads: 4 is twice that.
START_AGREE_TICKS = 4
LIMP_AT_END = ("The torque goes off next and the arm falls limp where it stands (from HOME: forward). Support it "
               "or clear its way, then press Enter ")
TORQUE_OFF_FAILED = ("TORQUE-OFF FAILED: the arm may still be energised and can move. "
                     "Switch off the arm's 12 V supply now, before touching it.")
LEFT_ENERGISED = ("THE ARM IS STILL ENERGISED: the script left the torque on, where the arm would drop. "
                  "Put a hand under the forearm and switch the arm's 12 V supply off.")
# The same with the support a tool names for its own pose (``BenchArm.support``): PF-1's gauge can sit under the
# forearm.
LEFT_ENERGISED_SUPPORTED = ("THE ARM IS STILL ENERGISED: the script left the torque on, where the arm would drop. "
                            "{support}, and switch the arm's 12 V supply off.")
NOT_ANSWERING = ("No answer from servo(s) {}: if the arm's 12 V supply is still on, switch it off before touching "
                 "the arm.")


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
    stopped: bool = False  # the leg was on the rail and did not run to its end: the arm halted part-way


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

    def __init__(self, bus, *, time_module=None, tower_kit=False, say=print, keep_torque=False):
        self.bus = bus
        self.fb = bus.fb
        self.time = driver_ast.fine_time() if time_module is None else time_module
        self.driver = d = driver_ast.load_driver(self.fb, self.time)
        self.geometry = driver_ast.load_geometry()
        self.tower_kit = bool(tower_kit)
        self.tower_env = {d["SCENE_PROFILE_ENV"]: d["scene_split"].PROFILE_TOWER} if tower_kit else {}
        node_type = type("BenchDriverNode", (BenchNode,),
                         {name: d[name] for name in driver_ast.METHODS if name != "probe_bus"})
        self.node = node_type(bus, self.time, say)
        self.period_s = 1.0 / d["LOOP_HZ"]
        self.closed = False
        self.keep_torque = bool(keep_torque)   # as after leave_energised, from the start (verifier finding RVQ-10)
        self.support = None                     # where a hand holds the arm left energised (None: LEFT_ENERGISED's)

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

    def halt(self):
        """No further goal: the rail emptied through the driver's single writer (``_replace_trajectory``), so
        the write loop writes nothing more and every servo holds the last goal it got — the arm stops where it
        is, torque kept."""
        self.node._replace_trajectory([], self.time.monotonic())

    def window_excess(self, reading):
        """Per joint of ``reading`` (five arm joints and the claw): ``(ticks, side)`` it lies outside its EEPROM
        window — the windows the driver's tower check judges a pose by (``TOWER_WINDOW_RAD``) — with ``side``
        ``"below"``, ``"above"`` or ``None`` (inside, 0.0 ticks)."""
        d = self.driver
        out = []
        for value, (lo, hi) in zip(list(reading)[:d["N_ARM_JOINTS"] + 1], d["TOWER_WINDOW_RAD"]):
            if value < lo:
                out.append(((lo - value) / d["RAD_PER_TICK"], "below"))
            elif value > hi:
                out.append(((value - hi) / d["RAD_PER_TICK"], "above"))
            else:
                out.append((0.0, None))
        return out

    def read_positions(self):
        """One fresh reading of the six joints (radians), or None: the driver's read, made up to
        ``GLIDE_READ_ATTEMPTS`` times while a reply is missing (a port error, an ``OSError``, counts as one)."""
        for _attempt in range(GLIDE_READ_ATTEMPTS):
            try:
                reading = self.node._read_positions_once()
            except OSError:
                reading = None
            if reading is not None:
                return reading
        return None

    def start_reading(self):
        """A glide's start: two consecutive readings (``read_positions``'s one read each) that agree within
        ``START_AGREE_TICKS`` on every joint, the later one; up to ``GLIDE_READ_ATTEMPTS + 1`` reads, so two dropped
        replies, or one corrupted, still leave a start. None if no two agree."""
        previous = None
        for _attempt in range(GLIDE_READ_ATTEMPTS + 1):
            try:
                reading = self.node._read_positions_once()
            except OSError:
                reading = None
            if reading is None:
                continue
            if previous is not None and all(abs(a - b) <= START_AGREE_TICKS * self.driver["RAD_PER_TICK"]
                                            for a, b in zip(previous, reading)):
                return reading
            previous = reading
        return None

    def held_goals(self):
        """The goals the six servos hold now (register 42, read back as written; radians), from two SYNC_READs that
        agree tick for tick — up to ``GLIDE_READ_ATTEMPTS + 1`` reads, so a dropped or corrupted reply is read again —
        or None."""
        d, fb = self.driver, self.fb
        ids = list(d["SERVO_IDS"])
        previous = None
        for _attempt in range(GLIDE_READ_ATTEMPTS + 1):
            try:
                with self.node._bus_lock:
                    replies = self.bus.sync_read(fb.REG_GOAL_POSITION, 2, ids)
            except OSError:
                replies = {}
            if any(sid not in replies for sid in ids):
                continue
            ticks = [fb.decode_sign_magnitude(fb.from_le16(replies[sid][1][0], replies[sid][1][1]), 15) for sid in ids]
            if ticks == previous:
                return [d["tick_to_rad"](tick, sign) for tick, sign in zip(ticks, d["JOINT_SIGNS"])]
            previous = ticks
        return None

    def torque_readings(self):
        """``{sid: Torque_Enable}`` of every servo that answered one SYNC_READ of register 40 (a port error: none)."""
        try:
            with self.node._bus_lock:
                return self.bus.torques(self.driver["SERVO_IDS"])
        except OSError:
            return {}

    def unpowered(self):
        """Why a glide may not start on the servos as they read now, or None: every servo must read
        ``Torque_Enable`` 1 (read up to ``GLIDE_READ_ATTEMPTS`` times while one does not answer). A servo that reset
        — a brown-out; it powers on with its torque off — is never glided, whatever ``_torque_on`` believes: a goal
        write may energise it by itself (F3, bench B7), past the driver's seed and its guards."""
        ids = self.driver["SERVO_IDS"]
        torques = {}
        for _attempt in range(GLIDE_READ_ATTEMPTS):
            torques = self.torque_readings()
            if len(torques) == len(ids):
                break
        off = [(sid, torques[sid]) for sid in ids if sid in torques and torques[sid] != 1]
        if off:
            return (", ".join(f"servo {sid} reads Torque_Enable {value}" for sid, value in off)
                    + " (a reset: a servo powers on with its torque off): no glide on a servo without torque")
        missing = [sid for sid in ids if sid not in torques]
        if missing:
            return f"no Torque_Enable reading of servo(s) {missing}: no glide"
        return None

    def health(self, sid):
        with self.node._bus_lock:
            return self.bus.health(sid)

    def feedback(self, sid):
        with self.node._bus_lock:
            return self.bus.feedback(sid)

    # ── motion ──────────────────────────────────────────────────────────────
    def glide_home(self, on_tick=None) -> Glide:
        """``run_home``'s glide on an energised arm; refused (the arm stays torqued where it stands) by the
        driver's floor check and, on the tower, its tower check, and before them by a servo without torque
        (``unpowered``). ``on_tick`` as in ``run``."""
        d, node = self.driver, self.node
        if not node._torque_on:
            return Glide(False, "energise first", None, None, None)
        unpowered = self.unpowered()
        if unpowered is not None:
            return Glide(False, unpowered, None, None, None)
        current = self.start_reading()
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
        stopped = self._execute(d["build_boot_home"](current), on_tick)
        return Glide(not stopped, stopped or "", tuple(current), depth, judged, bool(stopped))

    def glide_to(self, target, duration_s, on_tick=None, from_held=False) -> Glide:
        """A move to ``target`` (five arm joints and the claw) along the path of a program's leg — the server's
        ``build_segment`` quintic, installed whole (the product sends ~1 s chunks) — judged first by the
        driver's box model and, on the tower, its tower check, and before them by a servo without torque
        (``unpowered``); refused, nothing moves. ``on_tick`` as in ``run``. ``from_held``: the leg begins at the goals
        the servos hold (``held_goals``; the reading when they cannot be read), not at the reading: a gravity-loaded
        joint rests short of its goal by its position loop's error, and a leg begun at the reading first lowers its
        goal to it, so the joint drops by as much again. The checks then judge the leg from both."""
        d, node, fg = self.driver, self.node, self.geometry
        if not node._torque_on:
            return Glide(False, "energise first", None, None, None)
        unpowered = self.unpowered()
        if unpowered is not None:
            return Glide(False, unpowered, None, None, None)
        current = self.start_reading()
        if current is None:
            return Glide(False, "no reading of the arm", None, None, None)
        n = d["N_ARM_JOINTS"]
        target = [float(v) for v in target]
        held = self.held_goals() if from_held else None
        begins = [list(current)] + ([held] if held is not None else [])
        depths = [fg.swept_lowest_z(begin[:n], target[:n], fg.V1) for begin in begins]
        depth = min((v for v in depths if v is not None), default=None)
        tol = d["BOOT_HOME_FLOOR_TOL_M"]
        if tol > 0.0 and depth is not None and depth < -tol:
            return Glide(False, d["BOOT_HOME_FLOOR_REFUSAL_DE"], tuple(current), depth, None)
        judged = None
        if self.tower_kit:
            for begin in begins:
                judged = fg.tower_glide_decision(begin[:n + 1], target[:n + 1], d["ARM_PROFILE"],
                                                 d["TOWER_WINDOW_RAD"])
                if judged[0] != fg.TOWER_CLEAR:
                    message = (d["TOWER_GLIDE_REFUSAL_DE"] if judged[0] == fg.TOWER_REFUSED
                               else d["TOWER_GLIDE_UNJUDGEABLE_DE"])
                    return Glide(False, message, tuple(current), depth, judged)
        stopped = self._execute(quintic_leg(begins[-1][:n + 1], target[:n + 1], duration_s), on_tick)
        return Glide(not stopped, stopped or "", tuple(current), depth, judged, bool(stopped))

    def _execute(self, points, on_tick=None):
        """Put ``points`` on the rail (the single writer ``_replace_trajectory``) and run the loop until the write
        loop drops the finished leg (one second after its end, like the driver), never returning with it still on
        the rail (a stall moves its clock on, ``run``). ``None`` when it ran to its end, else why it did not: the
        driver emptied the rail (its bus-fault latch: a servo silent for ``READ_FAIL_STOP_S``), and the arm halted
        part-way (verifier finding RVQ-4)."""
        node = self.node
        generation = node._replace_trajectory(points, self.time.monotonic())
        end = points[-1][1] + 2.0
        while node._traj_points and node._traj_gen == generation:
            self.run(max(self.period_s, node._traj_start + end - self.time.monotonic()), on_tick=on_tick,
                     until_idle=True)
        if node._traj_gen == generation and not node._bus_fault:
            return None
        return ("stopped before its end: the driver's bus fault stopped the goal writes" if node._bus_fault
                else "stopped before its end: its leg was taken off the rail")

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
        ``until_idle``, until the rail is empty). ``on_tick(arm, k, t_s)`` after the period's read and before its
        goal write, so a check there decides whether that goal is written at all (an exception from it ends the run
        first: verifier finding RVQ-5).

        Both loops share this one thread, so whatever holds it up (a print into a console that takes no output, a
        slow read) holds up the goal writes too. A write step that comes more than two periods after the one before
        moves the trajectory's clock on by the delay beyond one period: the goal then advances along its path by one
        period a step, never by the stall in one jump (verifier finding P15-7). Below two periods it is jitter, or a
        coarse clock's step (15.6 ms on Windows before Python 3.13), and moving the clock would slow every leg
        (verifier finding RVQ-2). The rail itself is untouched (no ``_traj_gen`` bump): only its start time moves, as
        the write loop's own expiry leaves the generation."""
        node = self.node
        t0 = self.time.monotonic()
        k = 0
        last = None
        while self.time.monotonic() - t0 < seconds:
            node._read_tick()
            if on_tick is not None:
                on_tick(self, k, self.time.monotonic() - t0)
            now = self.time.monotonic()
            if last is not None and now - last > 2 * self.period_s:
                with node._traj_lock:
                    node._traj_start += now - last - self.period_s
            last = now
            self.write_step()
            if until_idle and not self.node._traj_points:
                return
            k += 1
            self.time.sleep(max(0.0, t0 + k * self.period_s - self.time.monotonic()))

    def hold(self, seconds, on_tick=None):
        """The arm held where its last goal put it (no writes): the driver's read loop only."""
        self.run(seconds, on_tick=on_tick)

    # ── leaving ─────────────────────────────────────────────────────────────
    def leave_energised(self):
        """Every way out from now on closes the port and sends no torque-off, until ``release_at_close``: the
        operator supports the arm and switches the 12 V off himself (a held pose a script could not glide back
        from, where a torque-off would drop the arm), or the script switches the torque off itself where it knows
        the arm safe. The servos hold their last goal until then."""
        self.keep_torque = True

    def release_at_close(self):
        """Undo ``leave_energised``: leaving switches the torque off again (the operator has answered
        ``LIMP_AT_END``)."""
        self.keep_torque = False

    def close(self):
        """Torque off (the driver's order), then the port. ``closed`` only once a torque-off is confirmed: a
        torque-off that fails or is interrupted (a second Ctrl+C) is tried once more, a failure is said
        loudly, the port stays open and a later call (``atexit``'s) tries again; an interrupt that arrived
        meanwhile is raised again once the torque-off is done. After ``leave_energised``: the port only, and, for an
        arm the session energised, a sentence read from the servos before the port closes, never from ``_torque_on``
        (a reset does not clear it): ``LEFT_ENERGISED`` (with a ``support``, ``LEFT_ENERGISED_SUPPORTED``) while one
        reads anything but Torque_Enable 0 (verifier finding FVQ-4: 2, 128 or a corrupted byte is no proof it holds
        nothing), ``NOT_ANSWERING`` for those that do not answer (a 12 V the operator switched off, a loose plug),
        nothing when all six read 0 (verifier finding RVQ-3: capitals the operator had already obeyed taught him to
        ignore them)."""
        if self.closed:
            return
        if self.keep_torque:
            torques = self.torque_readings() if self.node._torque_on else None
            self.closed = True
            self.bus.close()
            if torques is not None:
                silent = [sid for sid in self.driver["SERVO_IDS"] if sid not in torques]
                if any(value != 0 for value in torques.values()):
                    print(LEFT_ENERGISED if self.support is None
                          else LEFT_ENERGISED_SUPPORTED.format(support=self.support), file=sys.stderr, flush=True)
                elif silent:
                    print(NOT_ANSWERING.format(silent), file=sys.stderr, flush=True)
            return
        interrupt = None
        ok = False
        for _attempt in range(TORQUE_OFF_ATTEMPTS):
            try:
                ok = self.torque_off()
            except BaseException as exc:  # noqa: BLE001 - KeyboardInterrupt too: the arm comes first
                if not isinstance(exc, Exception):
                    interrupt = interrupt or exc
                ok = False
            if ok:
                break
        if ok:
            self.closed = True
            self.bus.close()
        else:
            print(TORQUE_OFF_FAILED, file=sys.stderr, flush=True)
        if interrupt is not None:
            raise interrupt

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False


def write_then_release(arm, ask, write):
    """``write()`` (a script's record), then — while the arm still holds — the operator asked before the
    torque goes off (``LIMP_AT_END``): also when the record is refused (its data is kept by
    ``record.write_record``), never a torque-off without the question. Only its answer releases the torque-off at
    the way out (``release_at_close``): after ``leave_energised``, a question that gets none (end of input, Ctrl+C)
    leaves the arm energised. Returns what ``write`` returns."""
    try:
        return write()
    finally:
        ask_then_release(arm, ask)


def ask_then_release(arm, ask):
    """While the arm still holds, the operator asked before the torque goes off (``LIMP_AT_END``); only an answer
    releases the torque-off at the way out (``release_at_close``)."""
    if arm.node._torque_on:
        ask(LIMP_AT_END)
        arm.release_at_close()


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
    """The operator's keyboard, the ONE reader of stdin in a bench process: a thread reads every line as it
    is typed and keeps it with the run time it arrived at, so a run never waits for the keyboard.
    ``drain()`` takes what was typed during a run (a meter reading, a plug event); ``ask(prompt)`` prints a
    question and waits for the next line typed after it (a line typed before the question is left for
    ``drain``, never taken as its answer); ``ask_while`` runs the caller's loop meanwhile. Before and after are
    the ORDER in which the reader received the lines, never their times: a run time is rounded to the
    millisecond and a clock can be coarser still, so a line read just before the question can carry the
    question's own time. Never mix it with ``input()``: two
    readers of one stdin race for every line. A test hands ``ScriptedLines`` instead."""

    def __init__(self, stream=None, clock=_real_time.monotonic, out=None):
        self._clock = clock
        self._t0 = clock()
        self._out = out
        self._lines = []      # (arrival number, run time, text)
        self._arrived = 0     # lines the reader has received so far
        self._eof = False
        self._changed = threading.Condition()
        thread = threading.Thread(target=self._read, args=(stream or sys.stdin,), name="bench-operator",
                                  daemon=True)
        thread.start()

    def _now(self):
        return round(self._clock() - self._t0, 3)

    def _read(self, stream):
        for line in iter(stream.readline, ""):
            with self._changed:
                self._lines.append((self._arrived, self._now(), line.strip()))
                self._arrived += 1
                self._changed.notify_all()
        with self._changed:
            self._eof = True
            self._changed.notify_all()

    def drain(self):
        """Every line not yet taken, as ``(run time, text)`` in the order typed."""
        with self._changed:
            out, self._lines = self._lines, []
        return [(t, text) for _number, t, text in out]

    def ask(self, prompt):
        """``prompt`` printed, then the first line typed after it. Waits in short slices, so Ctrl+C (and the
        SIGTERM ``protect`` turns into it) still ends the wait on Windows; EOF on stdin is ``EOFError``."""
        return self.ask_while(prompt, None)

    def ask_while(self, prompt, poll):
        """``ask``, with ``poll()`` called while the answer is awaited instead of waiting (each call a loop period
        of the caller's own work, as RG-H1's hold reads on while ``Hold done`` waits: verifier finding RVQ-9)."""
        out = self._out or sys.stdout
        with self._changed:
            asked = self._arrived   # every line received so far was typed before the question
        out.write(prompt)
        out.flush()
        while True:
            with self._changed:
                for i, (number, _t, text) in enumerate(self._lines):
                    if number >= asked:
                        del self._lines[i]
                        return text
                if self._eof:
                    raise EOFError("stdin closed")
                if poll is None:
                    self._changed.wait(0.1)
                    continue
            poll()


class ScriptedLines:
    """``OperatorLines`` for a test: ``drain()`` hands out one prepared batch per call."""

    def __init__(self, batches=()):
        self._batches = list(batches)

    def drain(self):
        return self._batches.pop(0) if self._batches else []
