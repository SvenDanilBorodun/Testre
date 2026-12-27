# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""``link_iface.ArmLink`` over spec B's ``ArmLinkClient``: the one module of the robot tier that imports it (spec C, C4-09).
When spec B changes a name before it freezes the seam (B18), it changes here and nowhere else.

It drops nothing and repeats nothing. Every sentence is spec B's: the client renders it, but for two of the board's warnings
(``health_warn``, ``status_bits``), whose parameters it does not take from the event: they are handed to spec B's
``texts_de`` here, or a student would no longer read that a servo is overloaded, as with today's driver."""

from __future__ import annotations

import functools
import math
from typing import Optional

from edubotics_armlink import client as _client
from edubotics_armlink import teleop as _teleop
from edubotics_boardproto import _generated as _wire
from edubotics_boardproto import codes, texts_de
from edubotics_proc import board_finding, servo_torque
from edubotics_robot.arm_bridge.link_iface import (STOPPED_SINCE, Answer, Event, LeaderReading, LinkState, Prepared, Sample,
                                                   Teleop)

ALL_SERVOS = 0x3F
WITHOUT_POWER = frozenset({"limp", "mixed_torque"})      # not all six hold, though the mask still tells of one not read as off yet
LINK_OK = 1 << _wire.BITS["state_flags"]["link_ok"]
CURRENT_A = 0.0065                  # one step of a servo's current reading (feetech_bus.REG_PRESENT_CURRENT)
_KERNEL = {number: name for name, number in _wire.ENUMS["kernel_state"].items()}
_WARNING = {number: name for name, number in _wire.ENUMS["health_warn_kind"].items()}
# Spec B's own table of what a latch is reported as, the other way round. A bus fault's event has a name of its own.
_LATCH_OF = {code: latch for latch, code in _teleop.LATCH_CODES if latch != "bus_fault"} | {"bus_fault_latched": "bus_fault"}


@functools.lru_cache(maxsize=256)
def _latches(mask: int) -> frozenset:
    return frozenset(name for name, bit in _wire.BITS["latch"].items() if mask & 1 << bit)


def _warning(event) -> str:
    """The sentence of a warning whose parameters stand in the event (``native/firmware/core/kernel.c``)."""
    servo = next((joint + 1 for joint in range(6) if event.joint_mask & 1 << joint), 0)
    if event.code == "status_bits":
        return texts_de.sentence("status_bits", sid=servo, error=event.data[0])
    if event.code == "health_warn":
        value = event.data[1]
        return texts_de.sentence("health_warn", kind=_WARNING[event.data[0]], sid=servo, temp=value,
                                 amps=value * CURRENT_A, volts=value / 10)
    return ""


class LinkAdapter:
    """``link_iface.ArmLink``."""

    def __init__(self, make_client) -> None:
        """``make_client(**callbacks)``: the client on this process's end of the pipe."""
        self.on_sample = self.on_event = self.on_link_state = self.on_leader = self.on_teleop_state = None
        self._heard_at = float("-inf")
        self._servos = servo_torque.ServoTorque()
        self._client = make_client(on_follower=self._sample, on_event=self._event, on_link_state=self._link_state,
                                   on_health=self._health, on_leader=self._leader, on_teleop_state=self._teleop)

    @classmethod
    def from_handle(cls, number: int) -> "LinkAdapter":
        return cls(functools.partial(_client.ArmLinkClient.from_handle, number))

    @classmethod
    def from_connection(cls, connection) -> "LinkAdapter":
        return cls(functools.partial(_client.ArmLinkClient.from_connection, connection))

    # ── the callbacks, on the client's reader thread ───────────────────────
    def _health(self, given) -> None:
        """Ten a second, also while a servo is missing and no whole reading comes."""
        self._heard_at = given.arrival_mono_ns / 1e9
        self._servos.health(given)

    def _sample(self, given) -> None:
        self._heard_at = given.arrival_mono_ns / 1e9
        powered = self._servos.state(given.board_us / 1e6, given.boot_id, given.torque_mask)
        state = _KERNEL.get(given.kernel_state, str(given.kernel_state))
        if self.on_sample is not None:
            self.on_sample(Sample(
                given.arrival_mono_ns / 1e9, given.board_us / 1e6, given.boot_id, state,
                given.torque_mask == ALL_SERVOS and state not in WITHOUT_POWER,
                powered, self._servos.whole, bool(given.flags & LINK_OK), _latches(given.latch_mask),
                given.q_rad, given.dq_rad_s, given.load_frac, given.stops, goal=given.goal_rad))

    def _event(self, given) -> None:
        if self.on_event is not None:
            self.on_event(Event(given.code, given.sentence_de or _warning(given), _LATCH_OF.get(given.code)))

    def _link_state(self, follower: str, leader: str, code: str) -> None:
        if self.on_link_state is not None:
            self.on_link_state(LinkState(follower, leader, code, _client.sentence(code)))

    def _leader(self, given) -> None:
        if self.on_leader is not None:
            self.on_leader(LeaderReading(given.request_mono_ns / 1e9, given.arrival_mono_ns / 1e9, given.ok_mask == ALL_SERVOS,
                                         given.action_rad))

    def _teleop(self, state: str, code: str) -> None:
        if self.on_teleop_state is not None:
            self.on_teleop_state(Teleop(state, code, _client.sentence(code)))

    # ── what never waits ───────────────────────────────────────────────────
    def heartbeat(self, sensor_age_s: float) -> bool:
        return self._client.heartbeat(sensor_age_s)

    def setpoint(self, position, velocity=None, span_s: float = 0.0) -> bool:
        return self._client.setpoint(position, velocity, span_s)

    def latch_sentence(self, latch: str) -> str:
        code = next(code for code, key in _LATCH_OF.items() if key == latch)
        return _client.sentence(code) or _client.sentence("latched")

    def stopped_sentence(self) -> str:
        return _client.sentence(STOPPED_SINCE)

    def heard_at(self) -> float:
        return self._heard_at

    def partial_samples(self) -> int:
        return self._client.stats().get("partial_samples", 0)

    # ── what waits for its answer ──────────────────────────────────────────
    @staticmethod
    def _answer(result) -> Answer:
        return Answer(result.ok, result.code, result.sentence_de,
                      result.ok and result.detail == _client.SUPERSEDED_DETAIL)

    def connect(self, timeout_s: float) -> Answer:
        return self._answer(self._client.connect(timeout_s))

    def trajectory(self, joint_names, points, purpose: str, stops: int) -> Answer:
        return self._answer(self._client.traj(joint_names, points, mode="replace", purpose=purpose, stops=stops))

    def stop_on_path(self) -> Answer:
        return self._answer(self._client.stop("path"))

    def mode(self, name: str, stops: Optional[int]) -> Answer:
        return self._answer(self._client.mode(name, stops=stops))

    def energise(self, stops: int, unless=None) -> Answer:
        return self._answer(self._client.energise(stops=stops, unless=unless))

    def torque_off(self) -> Answer:
        answer = self._answer(self._client.torque_off())
        if answer.ok:
            self._servos.let_go()
        return answer

    def teleop_prepare(self) -> Prepared:
        found = self._client.teleop_prepare()
        answer = self._answer(found.result)
        return Prepared(answer, tuple(found.leader_action_q), tuple(found.leader_speed_rad_s)) if answer.ok else Prepared(answer)

    def teleop_on(self, stops: int) -> Answer:
        return self._answer(self._client.teleop_on(stops=stops))

    def teleop_off(self) -> Answer:
        return self._answer(self._client.teleop_off())

    def clear_latch(self, keys, stops: int) -> Answer:
        return self._answer(self._client.clear_latch(keys, stops=stops))

    def finding(self) -> Optional[board_finding.Finding]:
        try:
            return board_finding.of(self._client.firmware_info())
        except ConnectionError:                  # no answer; the link's state says why
            return None
