# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The command rail ``/leader/joint_trajectory`` onto the board (spec C, C4-09; SPEC-B §8.3, §8.6, §8.10).

**Outside a cloud run** a message is one ``trajectory``, handed over as it was published. What is accepted, filled in,
clamped or refused is the arm link's, which does it as today's driver did.

**During a cloud run** a message is one setpoint. The first one switches the board into its setpoint mode, and there it
stays: a run that has no next action for 15 s needs nothing from here, the board holds the last one while heartbeats flow.
Two points are a row and the next one, so the board runs from one to the other; one point is a row alone, at whatever time
it stands, since today's driver applies the first point of a message at once (``EDUBOTICS_INFERENCE_NEXT_ROW=0`` sends it at
1.5 frame periods). The six joints are taken by name. A message that is anything else ends the run: it was planned for
another robot, and a guess would move this one. No slope, span or limit is judged here, that is the arm link's.

**A run ends once**, by the node's own ``_end_inference``, in the node's default group like its tick: by a timer that runs
once. Whatever latched the board, or the arm link that is gone, ended the setpoint mode too, so that run gets no setpoint
and no ``mode`` any more. A run whose first row waited for that mode while somebody stopped it sends no row, and a mode
whose answer was lost counts as entered (SPEC-B §8.12): the board may stand in it. A run that ended otherwise is followed by ``mode('hold')`` from the 20 Hz watch, asked again until
the board has answered. What a run has left on its way here is dropped, for as a trajectory it would run after the end: a
message is a run's while the watch has not seen that end with nothing waiting (``_run``).

``_lock`` keeps the two changes of mode, the setpoints and a glide apart. It is held for as long as a request takes, so the
link's own thread, which brings the answer, never waits for it: ``interrupted`` only sets what the others look at.

**``generation``** is the number of whoever moved or stopped the arm last. What sets out for more than one request (a press, a
service) takes it before its first wait and looks at it again right before each step: another number, and something newer
stopped the arm, or has it. That is the one rule against a stop that is wiped out by what was asked for before it."""

from __future__ import annotations

import itertools
import math
import threading

from rclpy.qos import QoSProfile
from trajectory_msgs.msg import JointTrajectory

from edubotics_robot import texts_de
from edubotics_robot.arm_bridge.readings import JOINT_NAMES
from edubotics_runtime.logger import Logger

TOPIC = "/leader/joint_trajectory"
END_REASON = "robot_error"
_LOGGER = Logger("edubotics_arm_bridge")


def seconds(duration) -> float:
    return duration.sec + duration.nanosec * 1e-9


def setpoint_of(message):
    """``(row,)`` or ``(row, velocity, span_s)``, in follower order; ``None``: no action for this arm."""
    names, points = list(message.joint_names), list(message.points)
    if sorted(names) != sorted(JOINT_NAMES) or not 1 <= len(points) <= 2:
        return None
    if any(len(point.positions) != len(names) or not all(map(math.isfinite, point.positions)) for point in points):
        return None
    row, *following = ([float(point.positions[names.index(name)]) for name in JOINT_NAMES] for point in points)
    if not following:
        return (row,)
    begins, ends = (seconds(point.time_from_start) for point in points)
    if begins != 0 or ends <= 0:
        return None
    return row, [(b - a) / ends for a, b in zip(row, following[0])], ends


class Rail:
    def __init__(self, link, server, refused) -> None:
        """``server()``: the node, or ``None``. ``refused(answer)`` hears of every message the board did not take."""
        self._link, self._server, self._refused = link, server, refused
        self._lock = threading.Lock()
        self._changes = itertools.count(1)
        self.generation = 0                  # of whoever moves the arm: another one, and an older one's glide is over
        self._run = None                     # the cloud run whose messages come, until the watch has seen its end
        self._entered = None                 # the one the board went into its setpoint mode for
        self._left = None                    # the one it left that mode under by itself
        self._over = None                    # the one that is being ended: it gets nothing any more

    def attach(self, node, group) -> None:
        self._subscription = node.create_subscription(JointTrajectory, TOPIC, self.on_message, QoSProfile(depth=10),
                                                      callback_group=group)

    @property
    def in_setpoint(self) -> bool:
        return self._entered is not None and self._entered is not self._left

    def _inferring(self) -> bool:
        return bool(getattr(self._server(), "on_inference", False))

    # ── the rail's own group ───────────────────────────────────────────────
    def on_message(self, message) -> None:
        of_a_run = self._run is not None         # before the lock: whoever has it may be the watch
        with self._lock:
            if self._inferring():
                refusal = self._set(message)
            elif of_a_run:
                return
            else:
                refusal = self._run_along(message.joint_names, [
                    (seconds(point.time_from_start), list(point.positions)) for point in message.points], "program")
        if refusal is not None:
            self._refused(refusal)

    def _run_along(self, names, points, purpose: str):
        answer = self._link.trajectory(list(names), points, purpose)
        if answer.ok or answer.code == "busy":               # „busy“: it may be on its way all the same
            self.generation = next(self._changes)
        return None if answer.ok else answer

    def _set(self, message):
        run = getattr(self._server(), "_cloud_run", None)
        if run is None:
            return None
        self._run = run
        if run is self._over:
            return None
        row = setpoint_of(message)
        if row is None:
            self.end(run, texts_de.CLOUD_BAD_ACTION_DE)
            return None
        if not self.in_setpoint:
            answer = self._link.mode("setpoint")
            if answer.overtaken:                 # a stop came first; the next message asks again, or none does
                return None
            if not answer.ok:
                self.end(run, answer.sentence_de)
                if answer.code != "busy":
                    return None
            self.generation = next(self._changes)
        self._entered = run                      # on „busy“ as well: then the watch says ``hold``
        if run is not self._over and self._inferring() and self._server()._cloud_run is run:
            self._link.setpoint(*row)
        return None

    # ── the bridge's other callbacks ───────────────────────────────────────
    def watch(self) -> None:
        """20 times a second: the board leaves the setpoint mode of a run that is over."""
        if self._run is None or self._inferring():
            return
        with self._lock:
            if self._inferring() or self.in_setpoint and self._link.mode("hold").code == "busy":
                return
            self._entered = None
            if not self._subscription.handle.has_data():
                self._run = None

    def glide(self, points, since: int):
        """``(its generation, None)`` or ``(None, why not)`` for the bridge's own way home, planned from a reading of
        generation ``since``. When somebody else has moved the arm since, or did while it was asked, both are ``None``."""
        with self._lock:
            if self.generation != since:
                return None, None
            mine = self.generation = next(self._changes)     # before it is asked: who interrupts meanwhile is seen
            answer = self._link.trajectory(JOINT_NAMES, points, "home")
            if answer.ok and not answer.overtaken or answer.code == "busy":      # then the check of the arrival tells
                return mine, None
            return None, None if answer.overtaken else answer

    def interrupted(self, reason_de=None) -> int:
        """Whatever moved the arm does so no longer, by the board's word or by somebody's; from any thread. ``reason_de``:
        the board, or the link to it, gave up by itself, and with that a cloud run is over. The new generation."""
        mine = self.generation = next(self._changes)
        run = getattr(self._server(), "_cloud_run", None)
        if reason_de is not None and run is not None:
            self._left = run
            self.end(run, reason_de)
        return mine

    def end(self, run, reason_de: str) -> None:
        """Once for a run, by whoever asks first: in the node's default group, so it never runs beside the node's tick."""
        server, made = self._server(), []
        if not server.context.ok():
            return                               # the tier's stop ends the run itself
        self._over = run

        def over() -> None:
            while made:
                server.destroy_timer(made.pop())
            if server._cloud_run is run:
                server._end_inference(reason_de, end_reason=END_REASON)
        _LOGGER.warning(f"a cloud run is ended by the arm bridge: {reason_de}")
        made.append(server.create_timer(0.001, over))
