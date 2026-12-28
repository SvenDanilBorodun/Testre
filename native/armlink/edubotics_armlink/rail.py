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
JUMP ``ok`` — an APPEND sent behind a refused JUMP would extend the previous path — one at a time, each
only once the previous one is ACKed ``ok`` — the board takes any APPEND that starts after its last queued
point, so one behind a lost one would join the queue and the board would drive a straight line across
the missing waypoints — and only while the board's queue has room: ``queue_free`` of the newest STATE
that already reflects the JUMP (its ``last_cmd_id``), less every frame sent since. A new message drops
every not-yet-sent APPEND of the previous one the moment its JUMP is sent (FX-C10).

**Ending early.** A JUMP the board refuses ends its message: nothing of it ran, and its ``Pending`` says
why. Any other frame refused or answered ``busy`` (an unknown fate: the session was lost) **aborts** the
message: nothing more of it is sent, ``on_abort(cause)`` reports it (``ABORTED``: the arm-link event
``traj_aborted``, its sentence in ``texts_de``) and, while the newest STATE says the board is MOVING or
STOPPING, the rail sends STOP HOLD_COMMANDED, so the arm stops on the path where it is instead of running
out the queued rest (again at the next STATE while it is answered ``busy``). Never in another state: a STOP
in TELEOP or SETPOINT would end that mode. A new board epoch ends the message too, without a STOP or a
report: the board restarted and says so itself.

**Another motion command ends the message** (review findings AL-R1, AL-R6, AL-R8). The rail's frames ride on
their message's motion epoch (``board_client``: the JUMP opens it, every APPEND is submitted with it), and any
MODE, STOP, TORQUE_OFF or JUMP from any caller — the engine, another producer, a second rail — opens a newer
one: the client answers the rail's frame in flight and every later one ``superseded`` and writes none of them
again. The message then ends ``superseded``: nothing reported (a student's own Stopp is no ``traj_aborted``),
``last_end`` and ``stats["superseded"]`` say so. There is no hook in the client's ``submit`` to bypass: an engine
that holds ``submit`` from before the rail existed, and a second rail, are arbitrated alike.

**A reconnect with a frame in flight ends the message, and it is never resumed** (owner decision, open
question 20 of review round 1): the client answers that frame ``busy`` and the rail aborts as above, even when
the board did apply it. A STATE cannot tell: its ``last_cmd_id`` counts every answered command, refused ones
included, and streaming on behind a refused APPEND would drive the straight line across the gap that one
APPEND in flight exists to prevent.

**The stops it knows of.** Every frame of a message names the board's ``stops`` its sender had read (``submit``'s
``stops``): a message from before a STOP never runs after it, whatever had cleared its latch.

**The STOP an aborted or superseded message owes** is dropped once a later motion command took the board over
(``motion_taken_over`` of the message's epoch): a STOP, TORQUE_OFF or MODE HOLD at once — each stops the board
itself — and a MODE or JUMP, the rail's own next message included, only once the board answered it ``ok``; while
that answer is outstanding the rail waits, and a MODE or JUMP the board refuses (a ``bad_mode`` while it still
runs the message) leaves the STOP owed (review AL-R8): the rail judges "the board moves" from a STATE one cycle
old, and the engine may have started TELEOP or SETPOINT in that cycle. The STOP itself is submitted with the epoch it was
decided in, so a command that opens a newer one an instant before it is handed over keeps it from being
written at all; it is then decided again against that command.

Thread use: ``on_state`` runs on the board client's feeding thread, ``submit`` on any thread, a board-client
callback included (the client's ``submit`` never waits and its callbacks run on the feeding thread only,
review AL-4); frames go out one sender at a time, in order. Neither waits for the board. ``on_abort`` runs on
whichever thread found the abort, outside the rail's locks, and must not block.
"""

from __future__ import annotations

import heapq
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
FRAMES_IN_FLIGHT_MAX = 1                # unanswered APPENDs at once: never one behind an unanswered one
PURPOSES = G.ENUMS["traj_purpose"]
ABORTED = "traj_aborted"                # the arm-link event of an aborted message
STOP_KIND = G.ENUMS["stop_kind"]["hold_commanded"]
_MOVING = frozenset(G.ENUMS["kernel_state"][name] for name in ("moving", "stopping"))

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
    ``op``, then ``stops``, ``flags``, ``purpose``, the count of the names, the names (u8 length + ASCII each) and every point as ``t_s`` f64,
    ``n_pos`` u8 and the positions as f64."""
    names = sum(1 + len(str(name).encode("utf-8")) for name in joint_names)
    return 4 + 1 + 7 + names + 2 + sum(8 + 1 + 8 * len(positions) for _t, positions in points)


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
    ``[(t_us, q)]``. The board's cycles fall on the samples, so it reproduces them exactly there.

    ``interpolate_trajectory`` at every sample, bit for bit, in one sweep instead of a search per sample
    (O((points + samples) · log points)): segment i joins a heap of indices once tᵢ ≤ τ and leaves it once
    tᵢ₊₁ < τ (one whose times go back, at once), so the heap's least index is the first segment that holds τ
    — the one the driver's search finds — however the times go back and forth."""
    last = max(1, math.ceil(max(t for _q, t in installed) * convert.US_PER_S / CYCLE_US) + 1)
    starts = sorted((installed[i][1], i) for i in range(len(installed) - 1))
    joined, holding, out = 0, [], []
    for k in range(last + 1):
        tau = k * CYCLE_US / convert.US_PER_S
        while joined < len(starts) and starts[joined][0] <= tau:
            heapq.heappush(holding, starts[joined][1])
            joined += 1
        while holding and installed[holding[0] + 1][1] < tau:
            heapq.heappop(holding)
        out.append((k * CYCLE_US, _sample(installed, tau, holding[0] if holding else None)))
    return out


def _sample(points, t, i) -> list:
    """``interpolate_trajectory(points, t)`` with its search answered: ``i`` is the first segment that holds
    ``t`` (None: none does)."""
    if t <= points[0][1]:
        return list(points[0][0])
    if t >= points[-1][1]:
        return list(points[-1][0])
    if i is None:
        return list(points[-1][0])
    q0, t0 = points[i]
    q1, t1 = points[i + 1]
    if t1 <= t0:
        return list(q1)
    s = (t - t0) / (t1 - t0)
    return [a + (b - a) * s for a, b in zip(q0, q1)]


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
        self.on_abort = None              # called with the cause of every aborted message
        self._lock = threading.RLock()
        self._send_lock = threading.RLock()
        self._sending = False
        self._measured = None             # the newest pose every servo answered for, radians
        self._torque_on = False
        self._bus_fault = False
        self._kernel_state = None
        self._boot_id = None
        self._frames = []                 # the unsent frames of the current message, in order
        self._jump = None                 # the current message's JUMP (a _Sent)
        self._sent = []                   # its frames sent and not yet reflected by a STATE
        self._free = None                 # queue_free of the newest STATE that reflects the JUMP
        self._free_cmd = 0                # that STATE's last_cmd_id
        self._epoch = 0                   # the current message's motion epoch (its JUMP opened it)
        self._stop_due = False            # an aborted or superseded message's STOP may still be owed
        self._stop_epoch = 0              # the epoch that STOP was decided in (its own once one went out)
        self._stop = None                 # the Pending of the last STOP sent
        self._reports = []                # aborts not yet reported to on_abort
        self.stats = dict.fromkeys(
            ("messages", "refused", "frames", "appends_dropped", "ended", "aborted", "superseded", "stops"), 0)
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
            self._kernel_state = f["kernel_state"]
            if self._jump is not None and self._jump.pending is not None and applied(self._jump.pending.cmd_id,
                                                                                    f["last_cmd_id"]):
                self._free = f["queue_free"]
                self._free_cmd = f["last_cmd_id"]
        self.pump()

    # ── a new message ──────────────────────────────────────────────────────
    def submit(self, joint_names, points, *, purpose: str = "program", stops: Optional[int] = None) -> bc.Pending:
        """A rail message: ``points`` = ``[(t_s, positions)]``, positions aligned to ``joint_names``. Returns
        the JUMP's ``Pending`` (done with its ACK), or one already done with the refusal; a refused message
        sends nothing and leaves the running trajectory as it is. ``stops``: what the sender knew of (None: the client's
        newest)."""
        purpose_id = PURPOSES[purpose]
        if too_large(joint_names, points):
            return self._refused("traj_too_large")
        with self._lock:
            measured, torque_on, bus_fault = self._measured, self._torque_on, self._bus_fault
        verdict = accept(joint_names, points, measured=measured, torque_on=torque_on, bus_fault=bus_fault)
        if verdict.code != "ok":
            return self._refused(verdict.code)
        frames = convert.traj_frames(plan(verdict.installed), purpose_id)
        if stops is not None:
            for frame in frames:
                frame["stops"] = stops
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
                self._epoch = pending.epoch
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
        """Send the current message's next frame when the board has room for it, or an aborted message's STOP;
        report aborts. Never waits: while another call is sending, that call sends what there is room for."""
        self._send()
        with self._lock:
            reports, self._reports = self._reports, []
        if self.on_abort is not None:
            for cause in reports:
                self.on_abort(cause)

    def _send(self) -> None:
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
                            break
                        entry = _Sent(len(frame["points"]))
                        self._sent.append(entry)
                        epoch = self._epoch
                    pending = self._client.submit("TRAJ", frame, epoch=epoch)
                    with self._lock:
                        entry.pending = pending
                        self.stats["frames"] += 1
                while True:
                    with self._lock:
                        due, epoch = self._stop_due, self._stop_epoch
                    # the epoch the decision is taken in: the STOP is written only while it is still the current one
                    current = self._client.motion_epoch
                    taken_over = self._client.motion_taken_over(epoch) if due else None
                    with self._lock:
                        if (self._stop_due, self._stop_epoch) == (due, epoch):     # else a frame settled meanwhile
                            stop = self._stop_now(taken_over)
                            break
                if stop:
                    pending = self._client.submit("STOP", {"kind": STOP_KIND}, epoch=current)
                    with self._lock:
                        if pending.done and pending.result.code == "superseded":
                            if self._stop_epoch == epoch:      # decided again against what superseded it
                                self._stop_epoch = current
                        else:
                            self._stop = pending
                            self._stop_epoch = pending.epoch
                            self.stats["stops"] += 1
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
        waiting = [e for e in self._sent if e is not self._jump and (e.pending is None or not e.pending.done)]
        if len(waiting) >= FRAMES_IN_FLIGHT_MAX:
            return None
        unreflected = sum(e.n for e in self._sent
                          if e.pending is None or not applied(e.pending.cmd_id, self._free_cmd))
        if len(self._frames[0]["points"]) > self._free - unreflected:
            return None
        return self._frames.pop(0)

    def _settle(self) -> None:
        """Forget the frames the newest reflecting STATE accounts for; end or abort the message on a refusal."""
        for entry in list(self._sent):
            pending = entry.pending
            if pending is None or not pending.done:
                continue
            if not pending.result.ok:
                code = pending.result.code
                if code == "superseded":
                    self._superseded()
                elif entry is self._jump and code != "busy":
                    self._end(code)
                else:
                    self._abort(code)
                return
            if entry is not self._jump and self._free is not None and applied(pending.cmd_id, self._free_cmd):
                self._sent.remove(entry)

    def _stop_now(self, taken_over) -> bool:
        """Whether to send the owed STOP now (called under the lock); ``taken_over``: ``motion_taken_over`` of its
        epoch."""
        if not self._stop_due:
            return False
        if taken_over:
            self._stop_due = False
            return False
        if taken_over is None:              # a later MODE or JUMP is unanswered: its answer decides
            return False
        if self._kernel_state not in _MOVING:
            self._stop_due = False
            return False
        if self._stop is not None and self._stop.done and self._stop.result.code != "busy":
            self._stop_due = False
            return False
        return self._stop is None or self._stop.done

    def _abort(self, code: str) -> None:
        self._end(code)
        self.stats["aborted"] += 1
        self._owe_stop()
        self._reports.append(code)

    def _superseded(self) -> None:
        """Another motion command opened a newer epoch: the message ends, nothing is reported."""
        self._end("superseded")
        self.stats["superseded"] += 1
        self._owe_stop()

    def _owe_stop(self) -> None:
        self._stop_due = True
        self._stop_epoch = self._epoch
        self._stop = None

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
