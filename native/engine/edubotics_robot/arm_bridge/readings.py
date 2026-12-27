# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The arm's readings: ``/joint_states``, and the newest one for whoever decides something (spec C, C4-09; SPEC-B §8.7).

A reading carries the board's own time and the moment it arrived. ``ClockMap`` makes the engine's monotonic time of the two,
which is the stamp that goes out: a backlog that comes in one burst after a stall keeps its real spacing. The board's clock
begins anew when the board does, so the map is a fresh one after another ``boot_id``, after a board time that went back and
after the follower's link was not ``ok`` for a while; the event ``boot`` alone changes nothing.

**Whoever decides goes by ``measured_s``, when a reading was true, never by its arrival.** When the arm link, the pipe or this
process stands still, readings pile up, and the first of them comes „now“ and shows where the arm stood before: a hand had
turned a joint meanwhile, and the look before the torque let it pass. ``ClockMap`` is no help there: it calls nothing older than
half a second, and after two seconds of silence the first reading of a backlog is its measure. ``BoardTime`` errs to the other
side."""

from __future__ import annotations

import math
import threading
import time
from typing import Optional

from physical_ai_server.communication.capture_timeline import ClockMap
from sensor_msgs.msg import JointState

from edubotics_robot.arm_bridge import driver
from edubotics_robot.arm_bridge.link_iface import MOVING, LinkState, Sample

JOINT_NAMES = driver.node.JOINT_NAMES
CLAW = len(JOINT_NAMES) - 1
UNKNOWN = float("-inf")
ERROR_S = 0.02                   # more than the quickest reading takes from the servos to the arm link: some milliseconds
FLOWS_S = 0.02                   # two cycles: of a longer pause no more than this counts as readings that came in time
LEARN_S = 0.1                    # of such readings
STEADY_S = 0.002                 # one that is quicker by more than this shows that a backlog is still draining
DRIFT = 0.0002                   # twice what two crystals drift apart
FORGET_S = 10.0
STOPPED_S = 0.5                  # fifty cycles without a reading
# As far as weight can hold a joint off its goal: 64 ticks, the most the tower guard's model gives any joint in any pose, and the 12
# that a servo may rest beside it (the bench's REST_TICKS). ``test_held_arm.py`` works it out from both.
HANGS_AT_MOST_RAD = 76 * 2 * math.pi / 4096


def begins_at(sample: Sample) -> list:
    """Where the next movement of the arm begins: at what its servos are told now.

    An arm hangs a little below that under its own weight. Whoever begins where it hangs sets every goal there, the arm hangs as much
    again below those, and with each step by hand and each start of a program it sinks further. The board says the goal in every
    reading, so nobody has to remember it: it is right after a stop on the path, a cloud run and a restart, and of a limp arm it
    is where the hand holds it.

    A joint that is further off its goal than weight explains is held there by something: it begins where it is and gives way. The
    claw has no such bound, a cube between its fingers holds it off, and its goal is what squeezes the cube. Of an arm that moves
    nobody can say it, nor of one without power: there it is where the arm is."""
    if sample.goal is None or not sample.torqued or sample.state in MOVING:
        return list(sample.position)
    return [goal if joint == CLAW or abs(goal - at) <= HANGS_AT_MOST_RAD else at
            for joint, (goal, at) in enumerate(zip(sample.goal, sample.position))]


class BoardTime:
    """The board's time on this PC's clock, for one start of the board, whatever becomes of the cable: how the two clocks lie does
    not depend on it, and a slower way than before makes a reading look older, never younger.

    ``arrival - board`` is what lies between the clocks and what the reading took. The least of it belongs to the reading that
    came quickest, so no reading was true later than its board time and that least, and ``ERROR_S`` is taken off for what even
    the quickest one took. **The least grows by what the crystals drift, and by nothing else.** Readings that all come late, because
    a backlog drains slowly or the arm link gets too little of a busy PC, look just like a clock that has jumped, and a monotonic
    clock does not. It is learned from readings that flow and get no quicker any more, anew after ``FORGET_S`` without one; a line
    that is late then cannot be told, but a session of the arm link begins with an answer within 0.15 s. Until it is known all
    readings are too old, never too young."""

    def __init__(self) -> None:
        self._least: Optional[float] = None
        self._last = UNKNOWN

    def of(self, arrival_s: float, board_s: float) -> float:
        pause, self._last = max(0.0, arrival_s - self._last), arrival_s
        took = arrival_s - board_s
        if pause > FORGET_S:
            self._least, self._first, self._quickest, self._flowed = None, took, took, 0.0
        elif self._least is not None:
            self._least = min(self._least + DRIFT * pause, took)
        else:
            self._quickest = min(self._quickest, took)
            self._flowed += min(pause, FLOWS_S)
            if took < self._first - STEADY_S:
                self._first, self._flowed = took, 0.0
            elif self._flowed >= LEARN_S:
                self._least = self._quickest
        return UNKNOWN if self._least is None else board_s + self._least - ERROR_S


class Readings:
    def __init__(self) -> None:
        self.newest: Optional[Sample] = None
        self._map, self._time = ClockMap(), BoardTime()
        self._was_away = False
        self._came = threading.Condition()
        self._publish = None

    def attach(self, node, publish) -> None:
        """``publish(publisher, message)``, once there is a node."""
        publisher = node.create_publisher(JointState, "/joint_states", 10)
        self._publish = lambda message: publish(publisher, message)

    def on_link_state(self, state: LinkState) -> None:
        if state.follower != "ok":
            self._was_away = self.newest is not None
        elif self._was_away:
            self._map, self._was_away = ClockMap(), False

    def dated(self, sample: Sample) -> Sample:
        """With ``measured_s``. Once for each, before anybody hears of it."""
        before = self.newest
        if before is not None and (sample.boot_id != before.boot_id or sample.board_s < before.board_s):
            self._map, self._time = ClockMap(), BoardTime()
        return sample._replace(measured_s=self._time.of(sample.arrival_s, sample.board_s))

    def on_sample(self, sample: Sample) -> None:
        at = self._map.map(sample.arrival_s, sample.board_s)
        with self._came:
            self.newest = sample
            self._came.notify_all()
        if self._publish is not None:
            message = JointState()
            message.header.stamp.sec, message.header.stamp.nanosec = divmod(int(at * 1e9), 1_000_000_000)
            message.name = list(JOINT_NAMES)
            message.position, message.velocity, message.effort = sample.position, sample.velocity, sample.load
            self._publish(message)

    def after(self, moment: float, within_s: float, so=lambda sample: True) -> Optional[Sample]:
        """A reading of how the arm was after ``moment``, one that is ``so``; or ``None``: there was none ``within_s``."""
        with self._came:
            there = self._came.wait_for(
                lambda: self.newest is not None and self.newest.measured_s > moment and so(self.newest), within_s)
            return self.newest if there else None

    def now(self, no_older_than_s: float) -> Optional[Sample]:
        """The newest reading, unless it is an old one: the arm may be anywhere by now."""
        newest = self.newest
        return newest if newest is not None and time.monotonic() - newest.measured_s <= no_older_than_s else None

    @property
    def stops(self) -> int:
        """The board's count of its stops as this tier knows it; 0, nobody's number, before the first reading. Whoever asks the board
        for something takes it FIRST and looks at the rail and its number then: a stop has shut the rail before its reading is here
        (``ArmBridge._on_sample``). So who has the new number finds the rail shut, and who has the old one is refused by the board."""
        newest = self.newest
        return 0 if newest is None else newest.stops

    def shown(self, no_older_than_s: float) -> Optional[Sample]:
        """``now``, and the newest while nobody knows its age: for what is said of the arm, never for what is done with it."""
        return self.newest if self.learns else self.now(no_older_than_s)

    @property
    def learns(self) -> bool:
        """Readings come, and nobody knows yet how old they are."""
        newest = self.newest
        return newest is not None and newest.measured_s == UNKNOWN and time.monotonic() - newest.arrival_s < STOPPED_S
