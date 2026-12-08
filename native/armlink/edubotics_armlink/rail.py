# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The command rail: what the arm link accepts as a rail message and how it reaches the board (spec B,
B13; main spec §8.6, §8.3 ``traj``; FX-C10, FX-C12, FX-A7).

**Acceptance** (``accept``) is today's V1 driver's ``FeetechArmNode._trajectory_cb``, in its order:
``torque_off`` → ``bus_fault`` → ``unknown_joints`` → ``non_finite`` → ``empty_trajectory``; the names
matched by name, every joint the message does not name (and every position beyond ``len(positions)``)
filled from the measured pose at receipt — HOME with the claw at 0.90 before the first reading. A
refused message changes nothing: the running trajectory, its unsent frames included, goes on. Two
refusals are the arm link's own: ``traj_too_large`` (the message's IPC request would exceed
``IPC_MAX_PAYLOAD``, decided before anything else, FX-A7) and ``time_range`` (a time beyond the board's
u32 µs offsets; the driver would take it, no producer comes near).

**The goal function** is the driver's: at τ after receipt, ``interpolate_trajectory(installed, τ)``
(ported here, AST-equal to the driver's), clamped and converted as ``_write_targets`` does. On the board
(``plan``): a message whose times strictly increase from t₀ ≥ 0, no two points closer than one board
cycle, goes as its own waypoints, subdivided at every radian-limit crossing (``convert.subdivide``);
any other — t₀ < 0, an equal or decreasing pair, points closer than 10 ms — is the ported
``interpolate_trajectory`` sampled at τ = k·10 ms up to max(tᵢ) + 10 ms, which the board reproduces
exactly at its cycles. The board clamps every cycle's goal into the command band itself.

**Streaming** (``Rail``). The first frame is a JUMP; the APPENDs follow only once the board ACKed that
JUMP ``ok`` — an APPEND sent behind a refused JUMP would extend the previous path — and only while the
board's queue has room: ``queue_free`` of the newest STATE that already reflects the JUMP (its
``last_cmd_id``), less every frame sent since. A new message drops every not-yet-sent APPEND of the
previous one the moment its JUMP is sent (FX-C10). A refused frame, a dropped session or a new board
epoch ends the message: nothing more of it is sent.

Thread use: ``on_state`` runs on the board client's feeding thread, ``submit`` on the caller's — never inside
a board-client callback, where it could wait for a sender that waits for that callback; frames go out one
sender at a time, in order. Neither waits for the board.
"""

from __future__ import annotations

import logging
import math
import threading
from typing import NamedTuple, Optional

from edubotics_boardproto import _generated as G
from edubotics_boardproto import arm_spec_gen as spec
from edubotics_boardproto import convert

from . import board_client as bc

log = logging.getLogger("edubotics_armlink.rail")

JOINT_NAMES = spec.JOINT_NAMES
HOME_JOINTS_RAD = spec.HOME_JOINTS_RAD
GRIPPER_OPEN_RAD = spec.GRIPPER_OPEN_RAD
N = len(JOINT_NAMES)

CYCLE_US = 10_000                       # the board's cycle: the resampling step
TIME_RANGE_MAX_S = 4294.0               # the board's u32 µs offsets, less the resampling tail
IPC_MAX_PAYLOAD = G.IPC_MAX_PAYLOAD     # appendix protocol §3.8 (FX-A7)
IPC_POINTS_MAX = 0xFFFF                 # I_REQUEST traj `n_points` is a u16
FRAMES_IN_FLIGHT_MAX = 4                # unanswered TRAJ frames at once (the board queues 16 commands)
PURPOSES = G.ENUMS["traj_purpose"]

TORQUE_MASK_ALL = (1 << N) - 1
_STATE_FLAG_BUS_FAULT = 1 << G.BITS["state_flags"]["bus_fault"]
_LATCH_BUS_FAULT = 1 << G.BITS["latch"]["bus_fault"]


class Accepted(NamedTuple):
    """``code`` ``"ok"`` with the driver's installed trajectory ``[(q, t_s)]``, or a refusal and None."""
    code: str
    installed: Optional[list]


def interpolate_trajectory(points: list[tuple[list[float], float]],
                           t: float) -> list[float] | None:
    """Linear interpolation of a densely-sampled (25–30 Hz quintic) trajectory
    at time ``t`` from its start. Past the end → the final point (hold); before
    the first point → the first point. ``None`` for an empty list. Pure —
    unit-tested without ROS."""
    if not points:
        return None
    if t <= points[0][1]:
        return list(points[0][0])
    if t >= points[-1][1]:
        return list(points[-1][0])
    for i in range(len(points) - 1):
        q0, t0 = points[i]
        q1, t1 = points[i + 1]
        if t0 <= t <= t1:
            if t1 <= t0:
                return list(q1)
            s = (t - t0) / (t1 - t0)
            return [a + (b - a) * s for a, b in zip(q0, q1)]
    return list(points[-1][0])


def ipc_payload_size(joint_names, points) -> int:
    """The bytes of the I_REQUEST payload that carries this rail message (appendix protocol §3.8): ``req``,
    ``op``, then ``flags``, ``purpose``, the names (u8 length + ASCII each) and every point as ``t_s`` f64,
    ``n_pos`` u8 and the positions as f64."""
    names = sum(1 + len(str(name).encode("utf-8")) for name in joint_names)
    return 4 + 1 + 3 + names + 2 + sum(8 + 1 + 8 * len(positions) for _t, positions in points)


def too_large(joint_names, points) -> bool:
    """Whether the message's IPC request cannot be sent (FX-A7: ``traj_too_large``)."""
    return len(points) > IPC_POINTS_MAX or ipc_payload_size(joint_names, points) > IPC_MAX_PAYLOAD


def home_pose() -> list:
    return list(HOME_JOINTS_RAD) + [GRIPPER_OPEN_RAD]


def accept(joint_names, points, *, measured, torque_on: bool, bus_fault: bool) -> Accepted:
    """The driver's ``_trajectory_cb`` on ``points`` = ``[(t_s, positions)]``: its refusals in its order, or
    the trajectory it would install, every point ``(q, t_s)`` with ``q`` in follower joint order."""
    if not torque_on:
        return Accepted("torque_off", None)
    if bus_fault:
        return Accepted("bus_fault", None)
    names = list(joint_names)
    index_map = [names.index(joint) if joint in names else -1 for joint in JOINT_NAMES]
    if all(i < 0 for i in index_map):
        return Accepted("unknown_joints", None)
    base = list(measured) if measured else home_pose()
    installed = []
    for t, positions in points:
        if not math.isfinite(t) or not all(math.isfinite(float(v)) for v in positions):
            return Accepted("non_finite", None)
        q = list(base)
        for k, src in enumerate(index_map):
            if 0 <= src < len(positions):
                q[k] = float(positions[src])
        installed.append((q, t))
    if not installed:
        return Accepted("empty_trajectory", None)
    if max(t for _q, t in installed) > TIME_RANGE_MAX_S:
        return Accepted("time_range", None)
    return Accepted("ok", installed)


def goes_direct(installed) -> bool:
    """Whether the trajectory goes to the board as its own waypoints: its µs times strictly increase from
    t₀ ≥ 0 and no two points are closer than one board cycle (else it is resampled)."""
    times = [convert.to_us(t) for _q, t in installed]
    return times[0] >= 0 and all(b - a >= CYCLE_US for a, b in zip(times, times[1:]))


def resample(installed) -> list:
    """The driver's goal function sampled at τ = k·10 ms from 0 to the first k·10 ms beyond max(tᵢ) + 10 ms:
    ``[(t_us, q)]``. The board's cycles fall on the samples, so it reproduces them exactly there."""
    last = max(1, math.ceil(max(t for _q, t in installed) * convert.US_PER_S / CYCLE_US) + 1)
    return [(k * CYCLE_US, interpolate_trajectory(installed, k * CYCLE_US / convert.US_PER_S))
            for k in range(last + 1)]


def plan(installed) -> list:
    """The board waypoints ``[(t_us, ticks)]`` of an accepted trajectory (see the module docstring)."""
    timed = convert.subdivide(installed) if goes_direct(installed) else resample(installed)
    return [(t_us, convert.waypoint_ticks(q)) for t_us, q in timed]


class _Sent:
    __slots__ = ("n", "pending")

    def __init__(self, n):
        self.n = n
        self.pending = None


class Rail:
    """The rail of one board client (spec B, B13): ``submit`` a message, feed ``on_state`` every STATE."""

    def __init__(self, client):
        self._client = client
        self._lock = threading.RLock()
        self._send_lock = threading.RLock()
        self._sending = False
        self._measured = None             # the newest pose every servo answered for, radians
        self._torque_on = False
        self._bus_fault = False
        self._boot_id = None
        self._frames = []                 # the unsent frames of the current message, in order
        self._jump = None                 # the current message's JUMP (a _Sent)
        self._sent = []                   # its frames sent and not yet reflected by a STATE
        self._free = None                 # queue_free of the newest STATE that reflects the JUMP
        self._free_cmd = 0                # that STATE's last_cmd_id
        self.stats = dict.fromkeys(("messages", "refused", "frames", "appends_dropped", "ended"), 0)
        self.last_end = None              # why the previous message stopped early (a code), or None

    # ── what the board says ────────────────────────────────────────────────
    def on_state(self, received) -> None:
        """Every STATE the board client delivers (``board_client.Received``)."""
        f = received.fields
        with self._lock:
            if self._boot_id is not None and received.boot_id != self._boot_id and self._frames:
                self._end("boot")        # the board restarted: its queue is gone, the rest has no base
            self._boot_id = received.boot_id
            if f["missed_mask"] == 0:
                self._measured = [convert.tick_to_rad(t, s) for t, s in zip(f["pos"], convert.JOINT_SIGNS)]
            self._torque_on = f["torque_mask"] == TORQUE_MASK_ALL
            self._bus_fault = bool(f["flags"] & _STATE_FLAG_BUS_FAULT or f["latch_mask"] & _LATCH_BUS_FAULT)
            if self._jump is not None and self._jump.pending is not None and applied(self._jump.pending.cmd_id,
                                                                                    f["last_cmd_id"]):
                self._free = f["queue_free"]
                self._free_cmd = f["last_cmd_id"]
        self.pump()

    # ── a new message ──────────────────────────────────────────────────────
    def submit(self, joint_names, points, *, purpose: str = "program") -> bc.Pending:
        """A rail message: ``points`` = ``[(t_s, positions)]``, positions aligned to ``joint_names``. Returns
        the JUMP's ``Pending`` (done with its ACK), or one already done with the refusal; a refused message
        sends nothing and leaves the running trajectory as it is."""
        purpose_id = PURPOSES[purpose]
        if too_large(joint_names, points):
            return self._refused("traj_too_large")
        with self._lock:
            measured, torque_on, bus_fault = self._measured, self._torque_on, self._bus_fault
        verdict = accept(joint_names, points, measured=measured, torque_on=torque_on, bus_fault=bus_fault)
        if verdict.code != "ok":
            return self._refused(verdict.code)
        frames = convert.traj_frames(plan(verdict.installed), purpose_id)
        with self._send_lock:
            with self._lock:
                self.stats["appends_dropped"] += len(self._frames)
                self._frames = []
                self._jump = _Sent(len(frames[0]["points"]))
                self._sent = [self._jump]
                self._free = None
                self.stats["messages"] += 1
            pending = self._client.submit("TRAJ", frames[0])
            with self._lock:
                self._jump.pending = pending
                self._frames = frames[1:]
                self.stats["frames"] += 1
        self.pump()
        return pending

    def _refused(self, code: str) -> bc.Pending:
        self.stats["refused"] += 1
        pending = bc.Pending("TRAJ", {}, 0)
        pending.result = bc.Result(code)
        return pending

    # ── streaming ──────────────────────────────────────────────────────────
    def pump(self) -> None:
        """Send the current message's next frames while the board has room for them. Never waits: while
        another call is sending, that call sends what there is room for."""
        if not self._send_lock.acquire(blocking=False):
            return
        try:
            if self._sending:
                return
            self._sending = True
            try:
                while True:
                    with self._lock:
                        frame = self._next_frame()
                        if frame is None:
                            return
                        entry = _Sent(len(frame["points"]))
                        self._sent.append(entry)
                    pending = self._client.submit("TRAJ", frame)
                    with self._lock:
                        entry.pending = pending
                        self.stats["frames"] += 1
            finally:
                self._sending = False
        finally:
            self._send_lock.release()

    def _next_frame(self) -> Optional[dict]:
        """The next APPEND to send now, or None (called under the lock)."""
        self._settle()
        if not self._frames or self._jump is None or self._jump.pending is None:
            return None
        result = self._jump.pending.result
        if result is None or not result.ok or self._free is None:
            return None
        waiting = [e for e in self._sent if e.pending is None or not e.pending.done]
        if len(waiting) >= FRAMES_IN_FLIGHT_MAX:
            return None
        unreflected = sum(e.n for e in self._sent
                          if e.pending is None or not applied(e.pending.cmd_id, self._free_cmd))
        if len(self._frames[0]["points"]) > self._free - unreflected:
            return None
        return self._frames.pop(0)

    def _settle(self) -> None:
        """Forget the frames the newest reflecting STATE accounts for; end the message on a refusal."""
        for entry in list(self._sent):
            pending = entry.pending
            if pending is None or not pending.done:
                continue
            if not pending.result.ok:
                self._end(pending.result.code)
                return
            if entry is not self._jump and self._free is not None and applied(pending.cmd_id, self._free_cmd):
                self._sent.remove(entry)

    def _end(self, code: str) -> None:
        if self._frames:
            log.warning("the rest of a rail message (%d frames) is not sent: %s", len(self._frames), code)
        self._frames = []
        self._sent = []
        self._jump = None
        self._free = None
        self.last_end = code
        self.stats["ended"] += 1


def applied(cmd_id: int, last_cmd_id: int) -> bool:
    """Whether a STATE whose ``last_cmd_id`` is ``last_cmd_id`` was sent after the command ``cmd_id`` was
    applied (the board applies commands in the order they arrive; ids wrap after 2³²−1)."""
    return cmd_id != 0 and (last_cmd_id - cmd_id) % 0x100000000 < 0x80000000
