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

An arm the student let go of, or that the board let go of after five minutes without the app, is nobody's to stiffen but
the student's."""

from __future__ import annotations

import time
from typing import Optional

from std_srvs.srv import SetBool

from edubotics_robot.arm_bridge import driver
from edubotics_robot.arm_bridge.link_iface import Answer

ALIAS = "/dynamixel_hardware_interface/set_dxl_torque"
MAY_PASS = frozenset({"read", "read_after_energise", "not_probed", "busy"})
PROBE_DECIDES = frozenset({"provision_fault", "not_probed", "bad_mode"})     # a board that lies limp refuses with none of them
FAULTS = frozenset({"provision_fault", "bus_silent", "boot_probing"})
ATTEMPTS, RETRY_S = driver.node.BOOT_TORQUE_ON_ATTEMPTS, driver.node.BOOT_TORQUE_ON_RETRY_S


class Services:
    def __init__(self, link, rail, power) -> None:
        self._link, self._rail, self._power = link, rail, power

    def attach(self, node, group) -> None:
        for name in (driver.node.TORQUE_SERVICE, ALIAS):
            node.create_service(SetBool, name, self.on_request, callback_group=group)

    def on_request(self, request, response):
        self._rail.interrupted()
        if request.data:
            answer = self._power.now()
        else:
            self._power.let_go()
            answer = self._link.torque_off()
        response.success, response.message = answer.ok, answer.sentence_de
        return response


class Power:
    def __init__(self, link, readings, ready, changed) -> None:
        """``ready()``: the arm is there and the engine sees it. ``changed()`` hears that ``refusal`` is another one."""
        self._link, self._readings, self._ready, self._changed = link, readings, ready, changed
        self.refusal: Optional[Answer] = None    # what stands between the arm and its power
        self._left = ATTEMPTS                    # tries
        self._next = 0.0
        self._by_itself = True                   # until a student decides about it
        self._waits_for_the_probe = False
        self._asked_at = 0.0

    def now(self) -> Answer:
        """One try, and what came of it stands."""
        self._asked_at = time.monotonic()
        answer = self._link.energise()
        self._stands(None if answer.ok else answer)
        return answer

    def wanted(self) -> bool:
        """The arm is there, and some of its servos are without power."""
        sample = self._readings.newest
        return sample is not None and not sample.torqued

    def let_go(self) -> None:
        """The student does without power, and nobody but a student brings it back."""
        self.decided()
        self._stands(None)

    def decided(self) -> None:
        """From here on the arm's power is the student's to say."""
        self._by_itself, self._left = False, 0

    def _stands(self, refusal: Optional[Answer]) -> None:
        if refusal != self.refusal:
            self.refusal = refusal
            self._changed()

    def tick(self) -> None:
        if not self._by_itself or not self._ready():
            return
        now, sample = time.monotonic(), self._readings.newest
        if sample is not None:
            if "idle_torque_off" in sample.latches:
                return
            if sample.state in FAULTS:
                self._waits_for_the_probe = True
            elif sample.state == "limp" and self._waits_for_the_probe and sample.arrival_s > self._asked_at:
                self._waits_for_the_probe, self._left, self._next = False, ATTEMPTS, now
        if self._left == 0 or now < self._next:
            return
        self._left, self._next = self._left - 1, now + RETRY_S
        answer = self.now()
        if answer.ok or answer.code not in MAY_PASS:
            self._left = 0
        if answer.code in PROBE_DECIDES:
            self._waits_for_the_probe = True
