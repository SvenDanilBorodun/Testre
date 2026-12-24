# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The arm's power (spec C, C4-09; owner: PLAN §2.4 „Boot“, „Energise“).

``Services``: ``/v1/set_torque`` and its alias, as the driver served them. ``Power``: the arm comes under power by itself at
the start, without a motion, because it sinks without; and once more when the board has found all of its servos after a
fault. Then the student's activation does it. The driver's rule for a refusal: what may pass is tried three times, 1.0 s
apart, one try to a tick, since a tick that slept would hold the watch over the board's mode; a joint that stands wrong is
said at once, and trying again changes nothing. What stands is on the System page and in the activation until it is gone.

By itself never again once a student decided about it, and never where it would wipe out why the board let go of the arm
(``EXPLAINED``)."""

from __future__ import annotations

import threading
import time
from typing import Optional

from std_srvs.srv import SetBool

from edubotics_robot.arm_bridge import driver
from edubotics_robot.arm_bridge.link_iface import Answer

ALIAS = "/dynamixel_hardware_interface/set_dxl_torque"
MAY_PASS = frozenset({"read", "read_after_energise", "not_probed", "busy"})
FAULTS = frozenset({"provision_fault", "bus_silent", "boot_probing"})
EXPLAINED = frozenset({"idle_torque_off", "runaway", "servo_torque_lost"})   # what an ``energise`` clears on the board
ATTEMPTS, RETRY_S = driver.node.BOOT_TORQUE_ON_ATTEMPTS, driver.node.BOOT_TORQUE_ON_RETRY_S
SILENT_S = driver.node.READ_FAIL_STOP_S      # without a whole reading for this long the board looks for its servos anew


class Services:
    def __init__(self, rail, power) -> None:
        self._rail, self._power = rail, power

    def attach(self, node, group) -> None:
        for name in (driver.node.TORQUE_SERVICE, ALIAS):
            node.create_service(SetBool, name, self.on_request, callback_group=group)

    def on_request(self, request, response):
        self._rail.interrupted()
        answer = self._power.now() if request.data else self._power.let_go()
        response.success, response.message = answer.ok, answer.sentence_de
        return response


class Power:
    def __init__(self, link, readings, ready, changed) -> None:
        """``ready()``: the arm is there and the engine sees it. ``changed()`` hears that ``refusal`` is another one."""
        self._link, self._readings, self._ready, self._changed = link, readings, ready, changed
        self.refusal: Optional[Answer] = None    # what stands between the arm and its power
        self._asking = threading.Lock()          # one at a time: no try by itself follows a student's „off“ or „on“
        self._left = ATTEMPTS                    # tries
        self._next = 0.0
        self._by_itself = True                   # until a student decides about it
        self._probing = False                    # the board looks for its servos, or did when the last reading came
        self._seen_at: Optional[float] = None
        self._there_since: Optional[float] = None

    def now(self) -> Answer:
        """One try, and what came of it stands."""
        with self._asking:
            return self._ask()

    def _ask(self) -> Answer:
        answer = self._link.energise()
        if answer.ok:
            self._left = 0
        self._stands(None if answer.ok else answer)
        return answer

    def wanted(self) -> bool:
        """The arm is there, and some of its servos are without power."""
        sample = self._readings.newest
        return sample is not None and not sample.torqued

    def let_go(self) -> Answer:
        """The student does without power, and nobody but a student brings it back."""
        with self._asking:
            self.decided()
            self._stands(None)
            return self._link.torque_off()

    def decided(self) -> None:
        """From here on the arm's power is the student's to say."""
        self._by_itself, self._left = False, 0

    def _stands(self, refusal: Optional[Answer]) -> None:
        if refusal != self.refusal:
            self.refusal = refusal
            self._changed()

    def on_sample(self, sample) -> None:
        """On the link's thread. A silent bus gives no whole reading, so its probe shows as a gap."""
        seen_at, self._seen_at = self._seen_at, sample.arrival_s
        if sample.state in FAULTS or seen_at is not None and sample.arrival_s - seen_at >= SILENT_S:
            self._probing = True
        elif sample.state == "limp" and self._probing:
            self._probing, self._next, self._left = False, 0.0, ATTEMPTS

    def tick(self) -> None:
        now, sample = time.monotonic(), self._readings.newest
        if not self._ready():
            self._there_since = None
            return
        if self._there_since is None:
            self._there_since = now
        if self._left == 0 or now < self._next:
            return
        if sample is None:
            if now - self._there_since < SILENT_S:
                return                           # the first one says whether the board let go of the arm by itself
            self._probing = True                 # the refusal says which servo is missing
        elif sample.latches & EXPLAINED:
            return
        with self._asking:
            if not self._by_itself or self._left == 0:
                return
            left, self._left, self._next = self._left - 1, 0, now + RETRY_S
            answer = self._ask()
            if not answer.ok and answer.code in MAY_PASS:
                self._left = max(left, self._left)       # the probe may have healed while this was asked
