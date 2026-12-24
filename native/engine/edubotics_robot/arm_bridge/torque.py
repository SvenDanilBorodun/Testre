# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The arm's power (spec C, C4-09; owner: PLAN §2.4 „Boot“, „Energise“).

``Services``: ``/v1/set_torque`` and its alias, as the driver served them. ``Power``: every torque-on of the native app.

**The driver's look comes first** (``driver.look``), on a reading that came after the question, right before the board is
asked. A limp arm is hands' to turn, and a servo that is switched on far outside its window turns the joint back through up
to half a circle. Without such a reading there is no torque: what nobody sees nobody switches on, and why it cannot be seen
is said instead. An arm that stands under power is not looked at. One torque-on of a limp arm is let through unseen: the one
after the student's own „off“ (``_in_the_hand``). Today's product looks at every start and never there, and whether it should
is the owner's to say. An arm that lost its power in any other way, by the 12 V, a cable, a restarted board or the board's
own five minutes, is looked at again: today that needs a new start, and a start looks.

**By itself the arm comes under power once, at the start a student asked for** (``asked_for``), because it sinks without. A
refusal is tried again as the driver does it: what may pass three times, 1.0 s apart, one try to a tick; a look that found a
joint turned too far, or nobody to look at, every five seconds until it is right, as the driver's own start waits. A servo
that is found again is one more reason to try at once. When it worked once, or a student decided, nothing here switches the
arm on any more, nor in a pair that came back by itself: whoever holds the limp arm would feel it stiffen. And never where it
would wipe out why the board let go of the arm (``EXPLAINED``).

What stands between the arm and its power is on the System page and in the activation until it is gone; a reading that shows
the arm under power is the end of it, whatever the last answer was."""

from __future__ import annotations

import threading
import time
from typing import Optional

from std_srvs.srv import SetBool

from edubotics_robot import texts_de
from edubotics_robot.arm_bridge import driver
from edubotics_robot.arm_bridge.link_iface import Answer

ALIAS = "/dynamixel_hardware_interface/set_dxl_torque"
MAY_PASS = frozenset({"read", "read_after_energise", "not_probed", "busy"})
FAULTS = frozenset({"provision_fault", "bus_silent", "boot_probing"})
EXPLAINED = frozenset({"idle_torque_off", "runaway", "servo_torque_lost"})   # what an ``energise`` clears on the board
ATTEMPTS, RETRY_S = driver.node.BOOT_TORQUE_ON_ATTEMPTS, driver.node.BOOT_TORQUE_ON_RETRY_S
LOOK_AGAIN_S = 5.0                           # as ``feetech_arm_node.main`` waits between two probes
SILENT_S = driver.node.READ_FAIL_STOP_S      # without a whole reading for this long the board looks for its servos anew
READING_S = 0.5                              # they come a hundred times a second; none for this long is a fault and no luck
NOT_TOLD = Answer(False, "station_silent", texts_de.STATION_SILENT_DE)
OVERTAKEN = Answer(False, "overtaken", texts_de.OVERTAKEN_DE)


class Services:
    def __init__(self, rail, power) -> None:
        self._rail, self._power = rail, power

    def attach(self, node, group) -> None:
        for name in (driver.node.TORQUE_SERVICE, ALIAS):
            node.create_service(SetBool, name, self.on_request, callback_group=group)

    def on_request(self, request, response):
        since = self._rail.interrupted()
        answer = self._power.now(lambda: self._rail.generation == since) if request.data else self._power.let_go()
        response.success, response.message = answer.ok, answer.sentence_de
        return response


class Power:
    def __init__(self, link, readings, asked_for: bool, *, ready, unseen, before, changed, stiff) -> None:
        """``asked_for``: a student's click brought this environment up. ``ready()``: the arm is there and the engine sees it.
        ``unseen()``: why there is no reading. ``before()``: whether the station knows that the torque is ``coming``, or it does
        not come. ``changed()`` is called when ``refusal`` is another one, ``stiff()`` when the arm came under power by itself."""
        self._link, self._readings = link, readings
        self._ready, self._unseen, self._before, self._changed, self._stiff = ready, unseen, before, changed, stiff
        self.refusal: Optional[Answer] = None    # what stands between the arm and its power
        self._by_the_look = False                # and it is a look's: nobody asked the board
        self._asking = threading.Lock()          # one at a time: no try by itself follows a student's „off“ or „on“
        self.by_itself = asked_for               # until it worked once, or a student decided
        self._left = ATTEMPTS                    # tries
        self._next = 0.0
        self._in_the_hand = False                # limp by the student's „off“, and nothing happened to the arm since
        self.coming = False                      # the torque was asked for, and no reading shows yet what came of it
        self._answered_at = float("inf")
        self._probing = False                    # the board looks for its servos, or did when the last reading came
        self._before_this = None                 # the last reading

    def now(self, still) -> Answer:
        """One try, for a student; what came of it stands. ``still()``: nothing that came later stopped it."""
        with self._asking:
            answer, _ = self._try(self._readings.after(time.monotonic(), READING_S), still)
            return answer

    def _try(self, reading, still) -> tuple:
        """``(the answer, whether the board was asked)``."""
        refusal = self._refusal(reading)
        if refusal is None:
            if not still():
                return OVERTAKEN, False
            self.coming, self._answered_at = True, float("inf")
            if not self._before():
                self.coming, refusal = False, NOT_TOLD
        if refusal is None:
            answer = self._link.energise()
            self._answered_at = time.monotonic()
            if answer.code == "busy" and self._seen(lambda sample: sample.torqued):
                answer = Answer(True)
            if answer.ok:
                self.by_itself, self._in_the_hand = False, False
        else:
            answer = refusal
        self._stands(None if answer.ok else answer, by_the_look=refusal is not None)
        return answer, refusal is None

    def _refusal(self, reading) -> Optional[Answer]:
        """Why the board is not even asked."""
        if self._in_the_hand or reading is not None and reading.torqued:
            return None
        if reading is None:
            return self._unseen()
        found = driver.look(reading.position)
        return None if found.code == "ok" else Answer(False, found.code, found.sentence_de)

    def _seen(self, wanted) -> bool:
        """The answer was lost: what the arm is now."""
        reading = self._readings.after(time.monotonic(), READING_S)
        return reading is not None and wanted(reading)

    def wanted(self) -> bool:
        """The arm is there, and some of its servos are without power."""
        sample = self._readings.newest
        return sample is not None and not sample.torqued

    def let_go(self) -> Answer:
        """The student does without power, and nobody but a student brings it back."""
        with self._asking:
            self.by_itself = False
            self._stands(None)
            held = self._readings.newest
            answer = self._link.torque_off()
            if answer.code == "busy" and self._seen(lambda sample: not sample.powered):
                answer = Answer(True)
            if answer.ok and held is not None and held.powered:
                self._in_the_hand = True
            return answer

    def _stands(self, refusal: Optional[Answer], by_the_look: bool = False) -> None:
        self._by_the_look = by_the_look
        if refusal != self.refusal:
            self.refusal = refusal
            self._changed()

    def on_sample(self, sample) -> None:
        """On the link's thread. A silent bus gives no whole reading, so its probe shows as a gap."""
        before, self._before_this = self._before_this, sample
        if sample.torqued or sample.arrival_s > self._answered_at:
            self.coming = False
        if sample.torqued:
            if self.refusal is not None:
                self._stands(None)
        elif before is not None and sample.boot_id != before.boot_id:
            self._in_the_hand = False
        if sample.state in FAULTS or before is None or sample.arrival_s - before.arrival_s >= SILENT_S:
            self._probing, self._in_the_hand = True, False
        elif sample.state == "limp" and self._probing:
            self._probing, self._next, self._left = False, 0.0, ATTEMPTS

    def tick(self) -> None:
        now = time.monotonic()
        if now < self._next or not self._ready():
            return
        if self.by_itself and self._left > 0:
            self._switch_on(now)
        elif self._by_the_look:                  # a student was refused: perhaps the joint is turned back by now
            with self._asking:
                reading = self._readings.now(READING_S)
                if self._by_the_look and reading is not None:
                    self._next = now + LOOK_AGAIN_S
                    self._stands(self._refusal(reading), by_the_look=True)

    def _switch_on(self, now: float) -> None:
        with self._asking:
            if not self.by_itself or self._left == 0:
                return
            reading = self._readings.after(now, READING_S)
            if reading is not None and reading.torqued:
                self.by_itself = False           # held since the environment before this one: it stays held
                self._stiff()
                return
            if reading is not None and reading.latches & EXPLAINED:
                self._next = now + RETRY_S
                return
            left, self._left = self._left - 1, 0
            answer, asked = self._try(reading, lambda: True)
            if answer.ok:
                self._stiff()
            elif not asked:
                self._left, self._next = max(left + 1, self._left), now + LOOK_AGAIN_S
            elif answer.code in MAY_PASS:
                self._left, self._next = max(left, self._left), now + RETRY_S       # the probe may have healed meanwhile
