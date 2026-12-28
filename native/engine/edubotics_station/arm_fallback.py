# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The station's own word with the arm while no robot tier has it (spec C, C4-09; seam §1; owner R7).

``Session`` is one client on an arm link that was started for it alone: an arm link serves one in its life. It never sends a
heartbeat, a motion or an ``energise``. ``Fallback`` is what remains when the tier is dead or hangs and the arm still
stands under power: where would it fall, and then, once the student holds it and said so, let go of it. The way around it,
who asks, holds the robot and has ended the pair's arm link first, is C5-04's; that a tier is alive is refused here."""

from __future__ import annotations

import multiprocessing
import threading
from typing import Optional

from edubotics_armlink.client import ArmLinkClient, FirmwareInfo, Result
from edubotics_proc import servo_torque
import edubotics_sources

CONNECT_S = 60.0                 # it looks at every port before it reads its pipe (``supervisor.LOOK_S``, which kills it)
FIRST_STATE_S = 5.0              # its first word on the arms follows its answer to the first hello
READING_S = 1.0                  # they come 50 times a second


class TierHasTheArm(RuntimeError):
    """A robot tier is alive, and with it the one arm link that may hold the ports."""


class Session:
    """``with Session(connection) as session``: connected, and what the arm link says of the arms is known. Raises
    ``ConnectionError`` when it gives no answer. Leaving ends the arm link; the arm's power stays as it is."""

    def __init__(self, connection) -> None:
        self._came = threading.Condition()
        self._states: list = []
        self._reading = self._powered = None
        self._servos = servo_torque.ServoTorque()
        self.leader_in_part_de = ""              # which servo of a leader does not answer; it follows the link state at once
        self._client = ArmLinkClient.from_connection(connection, on_follower=self._on_follower, on_link_state=self._on_state,
                                                     on_health=self._on_health, on_event=self._on_event)

    def _on_state(self, *state) -> None:
        with self._came:
            self._states.append(state)
            self._came.notify_all()

    def _on_event(self, event) -> None:
        if event.code == "leader_fingerprint":
            self.leader_in_part_de = event.sentence_de

    def _on_follower(self, sample) -> None:
        with self._came:
            self._reading = sample
            self._powered = self._servos.state(sample.board_us / 1e6, sample.boot_id, sample.torque_mask)
            self._came.notify_all()

    def _on_health(self, health) -> None:
        self._servos.health(health)

    def __enter__(self) -> "Session":
        try:
            answer = self._client.connect(CONNECT_S)
            with self._came:
                known = answer.ok and self._came.wait_for(lambda: self._states, FIRST_STATE_S)
            if not known or self._client.gone:
                raise ConnectionError(f"the arm link gave no answer ({answer.code})")
        except BaseException:
            self.__exit__()
            raise
        return self

    def __exit__(self, *exc) -> None:
        self._client.shutdown()
        self._client.close()

    @property
    def link_state(self) -> tuple:
        """``(follower, leader, code)``, the newest."""
        return self._states[-1]

    def firmware(self) -> FirmwareInfo:
        return self._client.firmware_info()

    def reading(self):
        """One new reading of all six servos (spec B's ``FollowerSample``), or ``None``: no whole one comes."""
        with self._came:
            before = self._reading
            self._came.wait_for(lambda: self._reading is not before, READING_S)
            return None if self._reading is before else self._reading

    def powered(self) -> Optional[bool]:
        """Whether a servo is under power, by a new reading and what the servos say; ``None``: nobody could tell."""
        if self.reading() is None:
            return None
        with self._came:
            self._came.wait_for(lambda: self._powered is not None, READING_S)
            return self._powered

    def torque_off(self) -> Result:
        return self._client.torque_off()


class Fallback:
    """``with Fallback(start, tier_is_alive) as arm``: ``arm.falls()``, and only when somebody holds it ``arm.let_go()``.

    ``start(ipc_handle)`` starts an arm link on that end of a new pipe; ``tier_is_alive()`` is the supervisor's word."""

    def __init__(self, start, tier_is_alive) -> None:
        self._start, self._tier_is_alive = start, tier_is_alive
        self._session: Optional[Session] = None

    def __enter__(self) -> "Fallback":
        if self._tier_is_alive():
            raise TierHasTheArm("the robot tier has the arm: it is ended first")
        ours, theirs = multiprocessing.Pipe(duplex=True)
        try:
            self._start(theirs.fileno())
        except BaseException:
            ours.close()
            raise
        finally:
            theirs.close()                       # or nobody here would see the arm link die
        self._session = Session(ours).__enter__()
        return self

    def __exit__(self, *exc) -> None:
        self._session.__exit__()

    def falls(self) -> str:
        """``forward``, ``back`` or ``unknown``: today's driver's own answer for where the arm stands."""
        reading = self._session.reading()
        if reading is None:
            return "unknown"
        return edubotics_sources.load(edubotics_sources.DRIVER_GEOMETRY).limp_fall_direction(reading.q_rad[:5])

    def let_go(self) -> Result:
        """The arm goes limp and falls: only on the word of whoever holds it."""
        return self._session.torque_off()
