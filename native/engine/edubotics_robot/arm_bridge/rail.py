# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The command rail ``/leader/joint_trajectory`` onto the board (spec C, C4-09; SPEC-B §8.3, §8.6, §8.10).

**Outside a cloud run** a message is one ``trajectory``, handed over as it was published. What is accepted, filled in,
clamped or refused is the arm link's, which does it as today's driver did. It is a whole movement (``takes_whole_movements``,
``D-20261227-a-movement-goes-out-whole``): the arm link keeps the board fed ahead of time, so a pause of the PC in the middle costs
nothing. The node plans the next one from where this one ENDS. So it is handed over in the thread that sent it (``at_once``), and
``publish`` returns when the arm link has answered: the node counts a movement's time only once it has begun, so none is cut short by
the one behind it, none waits in a queue, and a motion that did not reach the arm is over before its sender takes the next step
(``Events.broken``).

**A motion ends before its time** in two ways. The node ends it, for „Stopp“ or a press: ``brake``, from a thread beside the sender, which
may still be waiting for the movement's answer, and it returns once the arm stands. Or it was interrupted: then the rail is shut, and
``watch`` tells the board to stop. **Neither is told once, but for as long as the arm moves.** With the cable out nobody hears a stop,
and the board has up to 17 s of the path in hand when the cable is back. And a stop overtakes only what was asked for before it: a
movement whose sender has its number and has not asked yet reaches the arm BEHIND the stop, and nothing but its answer tells when that
is over. The board brakes along the path, and a second stop does not disturb it.

**What a student has read is over moves nothing any more** (``take_back``). Whoever asks and hears no answer in time gives up, and the
order may lie in the pipe of an arm link that stands still: a movement, a way home, a torque-on. When that goes on, the board does as it
was told, for it has only held and has counted no stop. No reading shows it in time, for the old ones come first. So a stop is due as
soon as the rail is shut, whatever the last reading says, and ``watch`` asks for it until any answer but ``busy`` comes: the arm link
sends nothing to the board that was asked for before a stop it has received. **It never meets the next press.** It is asked for in the
turn at the board, and whoever asks for something new there while one is due puts it in front (``_asks``), and is done with it.

**Shut** is the rail from the start, from an interruption (``interrupted`` with ``shut_de``) and whenever the card says that the
robot is not activated (``shut``), until the way home of an activation has gone through (``open``), and while a way home has the
arm (``claim``). So nothing of the node's moves the arm of a
robot nobody activated (owner Q-C6). It is worked out from two numbers: a way home opens it by its own, so whatever happened after
that way home began keeps it shut, whoever says so first.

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

``_lock`` is the turn at the board: a movement, a way home, a change of mode, a setpoint, a torque-on (``turn``) and the stop that is due
are asked for one after the other, for the board stops what it runs for a torque-on and says nothing. Whoever looks whether a movement
is under way does so in his turn, or one goes out between the look and the request. Not in it: the student's „off“ and ``brake``, which
wait for nobody, for the arm link lets them overtake and sends no older movement behind them, and the clearing of a latch, before which
``claim`` has ended the motions. It is held for as long as a request takes, so the link's own thread, which brings the answer, never
waits for it: ``interrupted`` only sets what the others look at. ``_numbers`` is held for the lines that count, and never over a wait.

**``generation``** is the number of whoever moved or stopped the arm last. What sets out for more than one request (a press, a
service) takes it before its first wait and looks at it again right before each step: another number, and something newer
stopped the arm, or has it. That is the one rule against a stop that is wiped out by what was asked for before it. Who then takes a
number of its own says with which it set out (``since``) and keeps that one if a stop came in between, so it is overtaken; a movement
of the node's is no stop, or no press would get past a program."""

from __future__ import annotations

import contextlib
import itertools
import math
import threading
import time

from physical_ai_server.workflow import trajectory_builder
from rclpy.qos import QoSProfile
from trajectory_msgs.msg import JointTrajectory

from edubotics_robot import texts_de
from edubotics_robot.arm_bridge.link_iface import MOVING, ON_A_PATH, STOPPED_SINCE, Answer
from edubotics_robot.arm_bridge.readings import JOINT_NAMES, begins_at
from edubotics_robot.arm_bridge.torque import READING_S
from edubotics_runtime.logger import Logger

TOPIC = "/leader/joint_trajectory"
END_REASON = "robot_error"
SHUT, CLAIMED = "rail_shut", "activating"        # the codes of a movement that was not even handed over
STOP_LOST = Answer(False, "stop_lost", texts_de.STOP_LOST_DE)
HOLDS_WITHIN_S = 3.0             # the quickest movement brakes for 0.4 s (2.83 rad/s, ``arm_spec.A_STOP_TICKS_S2``)
# The goal stands before the servos do: from 2.8 rad/s they trail it by 0.1 rad.
SETTLES_S = 0.6
STILL_S, STILL_RAD = 0.05, 2.5 * 2 * math.pi / 4096          # two ticks are a reading's own rounding, as for the bench's B4
FRESH_S = 0.5
ALONE = Answer(False, "link_lost")
_LOGGER = Logger("edubotics_arm_bridge")


def seconds(duration) -> float:
    return duration.sec + duration.nanosec * 1e-9


def still():
    """For ``Readings.after``: no joint has moved for ``STILL_S``. By where the arm is: what a real servo says of its speed at rest nobody
    has measured."""
    began = None

    def so(sample) -> bool:
        nonlocal began
        if began is None or max(abs(a - b) for a, b in zip(sample.position, began.position)) > STILL_RAD:
            began = sample
        return sample.measured_s - began.measured_s >= STILL_S
    return so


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
    def __init__(self, link, readings, server, broken, alone, leads=lambda: False) -> None:
        """``server()``: the node, or ``None``. ``broken(answer)``: a movement did not reach the arm, or its stop did not; in its
        sender's thread. ``alone()``: the board has had no heartbeat for so long that it holds the arm by itself.
        ``leads()``: the arm follows the leader."""
        self._link, self._readings, self._server, self._broken, self._alone = link, readings, server, broken, alone
        self._leads = leads
        self._lock, self._numbers = threading.Lock(), threading.Lock()
        self._changes = itertools.count(1)
        self.generation = 0                  # of whoever moves the arm: another one, and an older one's glide is over
        self._stopped = 0                    # the last of them that was not a movement of the node's
        self._movement = 0                   # … that was one
        self._braked = 0                     # … that was told to stop by whoever sent it
        self._told = 0                       # how often the board was told to
        self._due = False                    # a stop is, behind what was asked for until now
        # The number of the last interruption, and why the motion is over. The start is none: it has a number nobody ever had.
        self._closed = (-1, texts_de.NOT_ACTIVATED_DE)
        self._opened = -2                    # … of the way home whose activation has gone through
        self._claims = 0                     # how many ways home have the arm to themselves, or ways to the leader
        self._why_claimed = ""               # … and what the last of them tells whoever sends a movement
        self._entered = None                 # the one the board went into its setpoint mode for
        self._left = None                    # the one it left that mode under by itself
        self._over = None                    # the one that is being ended: it gets nothing any more

    def attach(self, node, group) -> None:
        from physical_ai_server.physical_ai_server import PhysicalAIServer      # its file is there by now, and no node of it yet

        trajectory_builder.takes_whole_movements(PhysicalAIServer._trajectory_publisher, self.brake, self.goes_on_from)
        subscription = node.create_subscription(JointTrajectory, TOPIC, self.on_row, QoSProfile(depth=10), callback_group=group)
        subscription.handle.at_once = self.at_once

    @property
    def in_setpoint(self) -> bool:
        return self._entered is not None and self._entered is not self._left

    @property
    def has_a_run(self) -> bool:
        """The arm is a cloud run's, or the board has not left its mode yet: there it refuses every motion."""
        return self.in_setpoint or self._inferring()

    def _inferring(self) -> bool:
        return bool(getattr(self._server(), "on_inference", False))

    def _new(self, closes_de: str = "", since=None) -> int:
        """``since`` instead of the new number when somebody has stopped the arm after it."""
        with self._numbers:
            overtaken = since is not None and self._stopped > since
            self.generation = self._stopped = mine = next(self._changes)
            if closes_de:
                self._closed = mine, closes_de
            return since if overtaken else mine

    def _new_movement(self) -> int:
        """The number of one of the node's; 0 while the rail is shut. In one step: whatever shuts it comes before or after."""
        with self._numbers:
            if self.shut_de:
                return 0
            self.generation = self._movement = mine = next(self._changes)
            return mine

    @property
    def shut_de(self) -> str:
        """Why nothing of the node's reaches the arm until the next activation; empty: it does."""
        number, why_de = self._closed
        return why_de if number > self._opened else ""

    @property
    def refusal_de(self) -> str:
        """Why nothing may be sent to the arm now: somebody has it, or the rail is shut. Empty: it may."""
        return self.claimed_de or self.shut_de

    @property
    def is_interrupted(self) -> bool:
        """The rail is shut, and nobody has moved the arm or asked for it since."""
        return bool(self.shut_de) and self.generation == self._closed[0]

    @property
    def is_stopped(self) -> bool:
        """The node has ended its last movement itself, and nobody has moved the arm since."""
        return self._braked == self.generation != 0

    def shut(self, why_de: str) -> None:
        """The card says that the robot is not activated, and this is its sentence: so nothing of the node's reaches the arm until a
        way home that begins after this. An interruption that still stands keeps its number, and this one is none of its own."""
        with self._numbers:
            self._closed = self._closed[0] if self.is_interrupted else next(self._changes), why_de
        self.take_back()

    def take_back(self) -> None:
        """Whoever has asked the board for something until now has given it up, and a student reads so: none of it moves the arm any
        more or puts it under power, also when it still lies in the pipe. From any thread, and it waits for nobody."""
        self._due = True

    @contextlib.contextmanager
    def turn(self, within_s: float):
        """Nobody else changes what the board does meanwhile, and no movement is on its way to it. ``False``: it was not free
        ``within_s``."""
        mine = self._lock.acquire(timeout=max(0.0, within_s))
        try:
            yield mine
        finally:
            if mine:
                self._lock.release()

    @contextlib.contextmanager
    def _asks(self):
        """The turn of who asks for something new. A stop that is due goes first: behind this it would meet it."""
        with self._lock:
            if self._due:
                self._due = False
                self._link.stop_on_path()
            yield

    # ── in the thread of whoever sent it ───────────────────────────────────
    def at_once(self, message) -> bool:
        """A movement. ``False``: a row of a cloud run, for the queue."""
        if self._inferring():
            return False
        with self._asks():
            self._leave_the_run()                # one that has just ended may have left the board in its setpoint mode
            lost = self._hand_over(message)
        if lost is not None:
            self._broken(lost)
        return True

    def _hand_over(self, message):
        """``None``, or the answer that says why the arm does not run it."""
        stops = self._readings.stops             # before the rail is looked at
        if why_de := self.claimed_de:
            return Answer(False, CLAIMED, why_de)
        if not self.shut_de and self._alone():
            return ALONE
        told, mine = self._told, self._new_movement()                # before it is asked: who stops it meanwhile is seen
        if not mine:
            return Answer(False, SHUT, self.shut_de)
        answer = self._link.trajectory(list(message.joint_names), [
            (seconds(point.time_from_start), list(point.positions)) for point in message.points], "program", stops,
            lambda: self._braked == mine or self.generation != mine)     # a stop overtakes only what has its place in the pipe
        # A stop that was asked for under the number before may be the one that overtook it. The arm link sends stops of its own, too.
        if answer.code == "empty_trajectory" or self._braked == mine or answer.overtaken and self._told != told:
            return None
        return answer if not answer.ok or answer.overtaken else None

    def brake(self) -> None:
        """The node ends its movement before its time. Returns once the arm stands: whatever the node does next, a hold where the arm
        is, a torque-on, another movement, begins from there. Nothing happens when somebody else has the arm by now: a way home, whoever
        interrupted."""
        mine = self._movement
        if self.generation != mine:
            return
        self._braked = mine
        if not self.comes_to_rest(mine):
            self._broken(STOP_LOST)

    def goes_on_from(self, reading) -> list:
        """Where a movement of the node's begins that it would begin at ``reading``. The last one has ended by its clock, and by the
        board's a moment later; and a PC may stand still just now, for as long as the board waits."""
        ends = self._readings.after(time.monotonic(), READING_S, lambda sample: sample.state not in ON_A_PATH)
        return list(reading) if ends is None else begins_at(ends)

    def comes_to_rest(self, mine: int) -> bool:
        """The board brakes along its path and holds, and the servos have come to rest behind it, or something newer than ``mine`` has
        the arm. ``False``: the board does not hold. It is told anew as soon as the arm sets out behind a stop, and when an answer was
        lost. A servo that never comes to rest is no stop that was lost."""
        by = time.monotonic() + HOLDS_WITHIN_S
        while self.generation == mine:
            self._told += 1
            self._link.stop_on_path()
            asked, rests = time.monotonic(), still()
            reading = self._readings.after(asked, max(0.0, by - asked), lambda sample: sample.state != "stopping")
            if reading is not None and reading.state not in MOVING:
                again = self._readings.after(asked, SETTLES_S, lambda sample: sample.state in MOVING or rests(sample))
                if again is None or again.state not in MOVING:
                    return True
            if time.monotonic() >= by:
                return False
        return True

    # ── the rail's own group ───────────────────────────────────────────────
    def on_row(self, message) -> None:
        with self._asks():
            if self._inferring():
                self._set(message)

    def _set(self, message) -> None:
        run = getattr(self._server(), "_cloud_run", None)
        if run is None or run is self._over:
            return
        stops = self._readings.stops             # before the rail is looked at
        row, why_de = setpoint_of(message), self.refusal_de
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
        """20 times a second: the board leaves the setpoint mode of a run that is over, and what is over ends for the board as well, as
        soon as it can be told and until it does."""
        reading = self._readings.now(FRESH_S)
        if self.is_interrupted and reading is not None and reading.state == "moving":
            self.take_back()
        if self._due or self._entered is not None and not self._inferring():
            with self._lock:
                self._leave_the_run()
                if self._due:                    # else whoever had the turn before has put it in front of his own
                    self._due = False            # before it is asked: what is given up while this waits needs one more
                    if self._link.stop_on_path().code == "busy":
                        self._due = True

    def _leave_the_run(self) -> None:
        if self._entered is None or self._inferring() or self.in_setpoint and self._link.mode("hold", None).code == "busy":
            return
        self._entered = None

    def claim(self, since: int, over_de: str = "", why_de: str = texts_de.NOT_WHILE_ACTIVATING_DE) -> int:
        """The arm is a way home's, or the leader's, until ``release``: nothing of the node's reaches it, and no movement of it is on its
        way any more. ``over_de``: one of the node's motions was, and it is over. The number everything newer is told apart by."""
        with self._asks():
            self._claims, self._why_claimed = self._claims + 1, why_de
            return self._new(over_de, since)

    def release(self) -> None:
        with self._lock:
            self._claims -= 1

    @property
    def claimed_de(self) -> str:
        """Whose the arm is, for whoever sends a movement: a way home's, or the leader's. Empty: the node's."""
        return self._why_claimed if self._claims else texts_de.LEADER_LEADS_DE if self._leads() else ""

    @property
    def claimed(self) -> bool:
        """Somebody has it by ``claim``, or it follows the leader."""
        return bool(self.claimed_de)

    def open(self, generation: int) -> None:
        """An activation has gone through whose way home had this number."""
        self._opened = generation

    def glide(self, points, since: int, stops: int, purpose: str = "home"):
        """``(its generation, None)`` or ``(None, why not)`` for a way of the bridge's own, planned from a reading of
        generation ``since`` and with its ``stops``. When somebody else has moved or stopped the arm since, or did while it was
        asked, both are ``None``.

        It goes by what the board says of its mode, and not by what ended the last run: a cable that is out ends one here at once, and
        there only after a second without a heartbeat. Back before that, the board stood in its setpoint mode for good and refused each
        way home."""
        with self._asks():
            if self._readings.newest.state == "setpoint" and not self._inferring():
                self._link.mode("hold", None)
            if self.generation != since:
                return None, None
            mine = self._new()                   # before it is asked: who interrupts meanwhile is seen
            answer = self._link.trajectory(JOINT_NAMES, points, purpose, stops, lambda: self.generation != mine)
            if answer.ok and not answer.overtaken or answer.code == "busy":      # then the check of the arrival tells
                return mine, None
            return None, None if answer.overtaken or answer.code == STOPPED_SINCE else answer

    def close(self) -> None:
        """The tier ends, and its heartbeats with it. Nothing of the node's goes out any more, and what moves the arm brakes now: by
        itself the board would do so a second later and keep that as a lost connection, which the next start then tells."""
        mine = self._new(texts_de.ENVIRONMENT_ENDS_DE)
        self.comes_to_rest(mine)
        with self._lock:                         # a movement that was on its way has its answer
            self.comes_to_rest(mine)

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
