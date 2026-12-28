# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The way home (spec C, C4-09; Appendix 2 T13): what today's driver decides, on the board's readings.

``run_home`` step by step, and what became of each:

* A limp arm is put under power first (``begin``), after the driver's look at it (``torque.Power``).
* The pose is read anew after that. The driver took the pose from before when that one reading failed; here readings come a
  hundred times a second, so none for ``READING_S`` is a fault and no pause of the PC, and a limp arm sinks. Without a new
  reading there is no glide.
* On the tower the torque-on may still be pulling a joint into its window: ``_reading_after_pull_in`` waits for it, the
  driver's own method, which needs nothing of its ``self`` but one reading at a time.
* The floor, then the tower, by the driver's functions. A refused glide sends nothing and leaves the arm under power.
* ``build_boot_home``'s 150 points as one message, from what the servos are told and not from where the arm hangs
  (``readings.begins_at``). It is judged where it was read, and only once it has come to rest, for which a path it is still on is
  braked: when a program has moved it since,
  nothing is sent (``Rail.glide``).
* The arrival is checked as the driver checked it, 0.7 s after the glide's end: once more from where the arm stopped, if the
  floor and the tower allow it, and then a warning. The driver wrote that into its log; here it stands on the activation's
  card. Whoever takes the rail meanwhile has it, and the check is over.

Whoever asks takes ``set_out()`` before anything else. What stops the arm, lets go of it or moves it from then on wins,
whatever this way home waits for at that moment: ``since`` is held against ``Rail.generation`` again before the torque comes
on, before the latches are cleared and before the glide is sent.

An activation alone begins it. The driver's two services for it, ``/v1/home`` and ``/edubotics/home_arm``, are not here: they
moved the arm before any press, and nobody in the native app called them."""

from __future__ import annotations

import threading
import time
from typing import NamedTuple, Optional

from edubotics_robot import texts_de
from edubotics_robot.arm_bridge import driver
from edubotics_robot.arm_bridge.link_iface import MOVING, ON_A_PATH
from edubotics_robot.arm_bridge.readings import begins_at
from edubotics_robot.arm_bridge.torque import AGE_S, READING_S
from edubotics_runtime.logger import Logger

AT_REST_S = driver.node.BOOT_HOME_VERIFY_SETTLE_S     # what the driver gives an arm to come to rest
ENDED_WITHIN_S = 20.0            # a program's start asks the camera first, and a program in Python or Java is ended over a socket
CHECKED_AFTER_S = driver.node.BOOT_HOME_DURATION_S + driver.node.BOOT_HOME_VERIFY_SETTLE_S
_LOGGER = Logger("edubotics_arm_bridge")


class Glide(NamedTuple):
    """``generation``: the arm is on its way home. ``refused_de``: it is not, and why. Neither: somebody else moves it, or
    stopped it."""

    generation: Optional[int] = None
    refused_de: str = ""


class _Reader:
    """What ``_reading_after_pull_in`` needs of the driver's node."""

    def __init__(self, readings) -> None:
        self._readings = readings

    def _read_positions_once(self):
        sample = self._readings.now(AGE_S)
        return None if sample is None else list(sample.position)


class Arrival(NamedTuple):
    """The arm has come home, or nearly (``warning_de``), under this number: a second try has one of its own. ``refused_de``: there is no
    robot to activate, for nobody sees the arm or the board does not take the second try."""

    generation: int
    warning_de: str = ""
    refused_de: str = ""


class Home:
    def __init__(self, link, readings, rail, power, motions, closing: threading.Event) -> None:
        self._link, self._readings, self._rail, self._power = link, readings, rail, power
        self._motions, self._closing = motions, closing

    def set_out(self) -> int:
        """What everything newer is told apart by."""
        return self._rail.generation

    def clear_the_way(self, since: int, over_de: str) -> bool:
        """Every motion of the node's that was asked for until now is over, and the arm stands. ``over_de``: one of them had the
        arm, and it is told so. ``False``: one does not end."""
        newest = self._readings.newest
        moves = bool(over_de) or newest is not None and newest.state in MOVING       # as after a cable that is just back
        if moves:
            self._rail.comes_to_rest(since)
        begun = time.monotonic()
        ended = self._motions.over(over_de or texts_de.NOT_WHILE_ACTIVATING_DE, ENDED_WITHIN_S)
        if moves:
            self._closing.wait(max(0.0, begun + AT_REST_S - time.monotonic()))
        return ended

    def _still(self, since: int) -> bool:
        return self._rail.generation == since

    def begin(self, since: int):
        """``None`` with the arm under power, or the ``Answer`` why it has none."""
        answer = self._power.now(since) if self._power.wanted() else None
        return None if answer is None or answer.ok else answer

    def _off_its_path(self, since: int):
        """A reading of the arm at rest, or on nobody's path. One from a moment ago, a way home before this one, is braked: it would go on
        for three seconds, and the last reading may be from before it began."""
        reading = self._readings.after(time.monotonic(), READING_S)
        if reading is None or reading.state not in ON_A_PATH:
            return reading
        self._rail.comes_to_rest(since)
        return self._readings.after(time.monotonic(), READING_S, lambda sample: sample.state not in ON_A_PATH)

    def glide(self, since: int, clear) -> Glide:
        """``clear(reading)`` is asked once nothing speaks against the glide any more; a sentence of its ends it."""
        reading = stands = self._off_its_path(since)
        if reading is None:                      # an arm that brakes trails its goal by up to 0.5 rad, and its goal would go back by that
            there = self._readings.now(READING_S) is not None
            return Glide(refused_de=texts_de.MOTION_STAYS_DE if there else driver.agent.MSG_NO_JOINTS)
        pose, unseen = list(reading.position), ""
        if driver.node.tower_check_on():
            before, pose = pose, driver.node.FeetechArmNode._reading_after_pull_in(_Reader(self._readings), pose)
            if pose is not before:               # it waited, and what it has may be from the beginning of that
                stands = self._readings.after(time.monotonic(), READING_S)
                pose, unseen = (pose, driver.agent.MSG_NO_JOINTS) if stands is None else (list(stands.position), "")
        refused = self._refusal(pose) or unseen
        if not self._still(since):               # first: an arm somebody let go of is judged as well, and that is no reason
            return Glide()                       # the latch of what came after the press is a later press's to clear
        if refused:
            return Glide(refused_de=refused)
        if refused := clear(reading):
            return Glide(refused_de=refused)
        return self._send(stands, since, reading.stops)

    @staticmethod
    def _refusal(pose) -> str:
        allowed, depth = driver.node.boot_home_floor_decision(pose)
        if not allowed:
            _LOGGER.info(f"the way home is refused: {depth * 1000:.0f} mm at its lowest point")
            return driver.node.BOOT_HOME_FLOOR_REFUSAL_DE
        allowed, refused_de, judged = driver.node.boot_home_tower_decision(pose)
        if not allowed:
            _LOGGER.info(f"the way home is refused at the camera tower: {judged}")
        return refused_de

    def _send(self, stands, since: int, stops: int) -> Glide:
        points = [(at, positions) for positions, at in driver.node.build_boot_home(begins_at(stands))]
        generation, refusal = self._rail.glide(points, since, stops)
        return Glide(generation, "" if refusal is None else refusal.sentence_de)

    def arrived(self, generation: int) -> Optional[Arrival]:
        """Once the glide is over. ``None``: the arm was somebody else's meanwhile, or the board stopped it, which says so itself."""
        target, sends = list(driver.node.HOME_JOINTS_RAD), driver.node.BOOT_HOME_VERIFY_MAX_SENDS
        for attempt in range(sends + 1):
            end = time.monotonic() + CHECKED_AFTER_S
            while (left := end - time.monotonic()) > 0:
                if self._closing.wait(min(left, 0.05)) or self._rail.generation != generation:
                    return None
            reading = self._readings.after(time.monotonic(), READING_S)
            if self._rail.generation != generation:
                return None
            verdict, off = driver.node.boot_home_verify_decision(
                None if reading is None else reading.position, target, driver.node.BOOT_HOME_VERIFY_TOL_RAD, attempt, sends)
            _LOGGER.info(f"the way home, try {attempt + 1}: {verdict}, joints {off} are off")
            if verdict == "arrived":
                return Arrival(generation)
            if verdict == "nodata":
                return Arrival(generation, refused_de=driver.agent.MSG_NO_JOINTS)
            if verdict == "resend" and self._power.has_power(reading):
                if (refused := driver.node.boot_home_resend_refusal(reading.position, off)) is not None:
                    return Arrival(generation, refused)
                again = self._send(reading, generation, reading.stops)
                if again.generation is None:
                    return Arrival(generation, refused_de=again.refused_de) if again.refused_de else None
                generation = again.generation
                continue
            return Arrival(generation, driver.agent.MSG_HOME_INCOMPLETE)
        return None
