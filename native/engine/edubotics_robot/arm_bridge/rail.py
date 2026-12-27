# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The command rail ``/leader/joint_trajectory`` onto the board (spec C, C4-09; SPEC-B §8.3, §8.6, §8.10).

**Outside a cloud run** a message is one ``trajectory``, handed over as it was published. What is accepted, filled in,
clamped or refused is the arm link's, which does it as today's driver did. It is a piece of a motion, and the node plans the
next one from where this one ENDS. So it is handed over in the thread that sent it (``at_once``), and ``publish`` returns when
the arm link has answered: the node counts a piece's time only once it has begun, so none is cut short by the one behind it, none
waits in a queue, and a motion whose piece did not reach the arm is over before its sender takes the next step (``Events.broken``).

**Shut** is the rail from an interruption (``interrupted`` with ``shut_de``) until the way home of an activation has gone through
(``open``), and while a way home has the arm (``claim``). It is worked out from two numbers: a way home opens it by its own, so
whatever happened after that way home began keeps it shut, whoever says so first.

**During a cloud run** a message is one setpoint. The first one switches the board into its setpoint mode, and there it
stays: a run that has no next action for 15 s needs nothing from here, the board holds the last one while heartbeats flow.
Two points are a row and the next one, so the board runs from one to the other; one point is a row alone, at whatever time
it stands, since today's driver applies the first point of a message at once (``EDUBOTICS_INFERENCE_NEXT_ROW=0`` sends it at
1.5 frame periods). The six joints are taken by name. A message that is anything else ends the run: it was planned for
another robot, and a guess would move this one. No slope, span or limit is judged here, that is the arm link's.

**A run ends once**, by the node's own ``_end_inference``, in the node's default group like its tick: by a timer that runs
once. Whatever latched the board, or the arm link that is gone, ended the setpoint mode too, so that run gets no setpoint
and no ``mode`` any more. A run whose first row waited for that mode while somebody stopped it sends no row, and a mode
whose answer was lost counts as entered (SPEC-B §8.12): the board may stand in it. A run that ended otherwise is followed by
``mode('hold')`` from the 20 Hz watch, asked again until the board has answered. What a run has left on its way here is
dropped: only its rows come through the queue.

``_lock`` is the turn at the board: a piece, a way home, a change of mode, a setpoint and a torque-on (``turn``) are asked for one
after the other, for the board stops what it runs for a torque-on and says nothing. Whoever looks whether a piece is under way
does so in his turn, or one goes out between the look and the request. Not in it: the student's „off“, which waits for nobody and
after which no piece is taken, and the clearing of a latch, before which ``claim`` has ended the pieces. It is held for as long
as a request takes, so the link's own thread, which brings the answer, never waits for it: ``interrupted`` only sets what the
others look at. ``_numbers`` is held for the lines that count, and never over a wait.

**``generation``** is the number of whoever moved or stopped the arm last. What sets out for more than one request (a press, a
service) takes it before its first wait and looks at it again right before each step: another number, and something newer
stopped the arm, or has it. That is the one rule against a stop that is wiped out by what was asked for before it. Who then takes a
number of its own says with which it set out (``since``) and keeps that one if a stop came in between, so it is overtaken; a piece
of the node's is no stop, or no press would get past a program."""

from __future__ import annotations

import contextlib
import itertools
import math
import threading

from rclpy.qos import QoSProfile
from trajectory_msgs.msg import JointTrajectory

from edubotics_robot import texts_de
from edubotics_robot.arm_bridge.link_iface import STOPPED_SINCE, Answer
from edubotics_robot.arm_bridge.readings import JOINT_NAMES
from edubotics_runtime.logger import Logger

TOPIC = "/leader/joint_trajectory"
END_REASON = "robot_error"
MOVES_S = 0.5                                    # what an older reading says of the arm is not how it is now
SHUT, CLAIMED = "rail_shut", "activating"        # the codes of a piece that was not even handed over
ALONE = Answer(False, "link_lost")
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
    def __init__(self, link, readings, server, broken, alone) -> None:
        """``server()``: the node, or ``None``. ``broken(answer)``: a piece of a motion did not reach the arm; in its sender's
        thread. ``alone()``: the board has had no heartbeat for so long that it holds the arm by itself."""
        self._link, self._readings, self._server, self._broken, self._alone = link, readings, server, broken, alone
        self._lock, self._numbers = threading.Lock(), threading.Lock()
        self._changes = itertools.count(1)
        self.generation = 0                  # of whoever moves the arm: another one, and an older one's glide is over
        self._stopped = 0                    # the last of them that was not a piece of the node's
        self._closed = (0, "")               # the number of the last interruption, and why the motion is over
        self._opened = 0                     # … of the way home whose activation has gone through
        self._claims = 0                     # how many ways home have the arm to themselves
        self._entered = None                 # the one the board went into its setpoint mode for
        self._left = None                    # the one it left that mode under by itself
        self._over = None                    # the one that is being ended: it gets nothing any more

    def attach(self, node, group) -> None:
        subscription = node.create_subscription(JointTrajectory, TOPIC, self.on_row, QoSProfile(depth=10), callback_group=group)
        subscription.handle.at_once = self.at_once

    @property
    def in_setpoint(self) -> bool:
        return self._entered is not None and self._entered is not self._left

    def _inferring(self) -> bool:
        return bool(getattr(self._server(), "on_inference", False))

    def _new(self, closes_de: str = "", since=None, a_piece: bool = False) -> int:
        """``since`` instead of the new number when somebody has stopped the arm after it. 0: a piece, and the rail is shut."""
        with self._numbers:
            if a_piece and self.shut_de:
                return 0
            overtaken = since is not None and self._stopped > since
            self.generation = mine = next(self._changes)
            if not a_piece:
                self._stopped = mine
            if closes_de:
                self._closed = mine, closes_de
            return since if overtaken else mine

    @property
    def shut_de(self) -> str:
        """Why nothing of the node's reaches the arm until the next activation; empty: it does."""
        number, why_de = self._closed
        return why_de if number > self._opened else ""

    def says(self, why_de: str) -> None:
        """What the card says since: a shut rail refuses with the sentence that leads out now."""
        with self._numbers:
            if self.shut_de:
                self._closed = self._closed[0], why_de

    @contextlib.contextmanager
    def turn(self, within_s: float):
        """Nobody else changes what the board does meanwhile, and no piece is on its way to it. ``False``: it was not free
        ``within_s``."""
        mine = self._lock.acquire(timeout=max(0.0, within_s))
        try:
            yield mine
        finally:
            if mine:
                self._lock.release()

    # ── in the thread of whoever sent it ───────────────────────────────────
    def at_once(self, message) -> bool:
        """A piece of a motion. ``False``: a row of a cloud run, for the queue."""
        if self._inferring():
            return False
        with self._lock:
            self._leave_the_run()                # one that has just ended may have left the board in its setpoint mode
            lost = self._hand_over(message)
        if lost is not None:
            self._broken(lost)
        return True

    def _hand_over(self, message):
        """``None``, or the answer that says why the arm does not run it."""
        stops = self._readings.stops             # before the rail is looked at
        if self._claims:
            return Answer(False, CLAIMED, texts_de.NOT_WHILE_ACTIVATING_DE)
        if why_de := self.shut_de:
            return Answer(False, SHUT, why_de)
        if self._alone():
            return ALONE
        answer = self._link.trajectory(list(message.joint_names), [
            (seconds(point.time_from_start), list(point.positions)) for point in message.points], "program", stops)
        if answer.code == "empty_trajectory":    # nothing was to run
            return None
        if not answer.ok or answer.overtaken:
            return answer
        if not self._new(a_piece=True):          # interrupted while it was on its way, and the board, which only held, runs it
            self._link.mode("hold", None)
            return Answer(False, STOPPED_SINCE)
        return None

    # ── the rail's own group ───────────────────────────────────────────────
    def on_row(self, message) -> None:
        with self._lock:
            if self._inferring():
                self._set(message)

    def _set(self, message) -> None:
        run = getattr(self._server(), "_cloud_run", None)
        if run is None or run is self._over:
            return
        stops = self._readings.stops             # before the rail is looked at
        row, why_de = setpoint_of(message), texts_de.NOT_WHILE_ACTIVATING_DE if self._claims else self.shut_de
        if why_de or row is None:
            self.end(run, why_de or texts_de.CLOUD_BAD_ACTION_DE)
            return
        if not self.in_setpoint:
            answer = self._link.mode("setpoint", stops)
            if answer.overtaken or answer.code == STOPPED_SINCE:     # a stop came first; the next message asks again, or none does
                return
            if not answer.ok:
                self.end(run, answer.sentence_de)
                if answer.code != "busy":
                    return
            self._new()
        self._entered = run                      # on „busy“ as well: then the watch says ``hold``
        if run is not self._over and self._inferring() and self._server()._cloud_run is run:
            self._link.setpoint(*row)

    # ── the bridge's other callbacks ───────────────────────────────────────
    def watch(self) -> None:
        """20 times a second: the board leaves the setpoint mode of a run that is over, and what it does behind an interruption."""
        if self._entered is not None and not self._inferring():
            with self._lock:
                self._leave_the_run()
        if self._runs_late():
            with self._lock:
                if self._runs_late():
                    self._link.mode("hold", None)

    def _runs_late(self) -> bool:
        """A piece from before the interruption for whose answer nobody waits any more. It lay in the pipe while the arm link stood still,
        and a board that only held had latched nothing and took it: the arm moved on for 1.2 s after the student had read that it had
        stopped."""
        reading = self._readings.now(MOVES_S)
        return bool(self.shut_de) and self.generation == self._closed[0] and reading is not None and reading.state == "moving"

    def _leave_the_run(self) -> None:
        if self._entered is None or self._inferring() or self.in_setpoint and self._link.mode("hold", None).code == "busy":
            return
        self._entered = None

    def claim(self, since: int, over_de: str = "") -> int:
        """The arm is a way home's until ``release``: nothing of the node's reaches it, and none of its pieces is on its way any
        more. ``over_de``: one of the node's motions was, and it is over. The number everything newer is told apart by."""
        with self._lock:
            self._claims += 1
            return self._new(over_de, since)

    def release(self) -> None:
        with self._lock:
            self._claims -= 1

    @property
    def claimed(self) -> bool:
        return self._claims > 0

    def open(self, generation: int) -> None:
        """An activation has gone through whose way home had this number."""
        self._opened = generation

    def halt(self, mine: int) -> None:
        """The board stops where it was told to be, unless something newer than ``mine`` has the arm."""
        with self._lock:
            if self.generation == mine:
                self._link.mode("hold", None)

    def glide(self, points, since: int, stops: int):
        """``(its generation, None)`` or ``(None, why not)`` for the bridge's own way home, planned from a reading of
        generation ``since`` and with its ``stops``. When somebody else has moved or stopped the arm since, or did while it was
        asked, both are ``None``.

        It goes by what the board says of its mode, and not by what ended the last run: a cable that is out ends one here at once, and
        there only after a second without a heartbeat. Back before that, the board stood in its setpoint mode for good and refused each
        way home."""
        with self._lock:
            if self._readings.newest.state == "setpoint" and not self._inferring():
                self._link.mode("hold", None)
            if self.generation != since:
                return None, None
            mine = self._new()                   # before it is asked: who interrupts meanwhile is seen
            answer = self._link.trajectory(JOINT_NAMES, points, "home", stops)
            if answer.ok and not answer.overtaken or answer.code == "busy":      # then the check of the arrival tells
                return mine, None
            return None, None if answer.overtaken or answer.code == STOPPED_SINCE else answer

    def interrupted(self, reason_de=None, shut_de: str = "", since=None) -> int:
        """Whatever moved the arm does so no longer, by the board's word or by somebody's; from any thread. ``reason_de``:
        the board, or the link to it, gave up by itself, and with that a cloud run is over. ``shut_de``: a motion of the node's is
        over, and nothing of the node's moves the arm until the next activation. The new generation."""
        mine = self._new(shut_de, since)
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
