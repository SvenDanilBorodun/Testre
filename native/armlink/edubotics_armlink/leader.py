# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The leader arm: its fingerprint before every PREPARE, its sampling (spec B, B13; appendix protocol §6.5;
owner Q-B2 / D-B20; FX-C9, FX-E10).

**Fingerprint** (``fingerprint``), read-only through ``LeaderBus``; the arm link never writes a leader to
"fix" it. First every servo of ids 11–16 must answer (else ``leader_fingerprint`` / ``missing`` — or
``follower_on_leader_port`` when ids 1–6 answer instead); then, servo by servo, what provisioning
leaves: an accepted model, mode 0, Phase bit 4 clear, the windows within ±1 tick of the leader spec's,
``Return_Delay`` 0 (only once B9 has read register 7: ``spec.RETURN_DELAY_CHECKED``, as on the board),
``Response_Status_Level`` 1 (``Lock`` is not checked: register 55 is RAM, power-on 1, FX-C9); last the
three reads that make it structurally limp, servo by servo: ``Max_Torque_Limit`` (16) = 0 (else
``max_torque``), RAM ``Torque_Limit`` (48) = 0 (else ``torque_limit_ram``: the servo copies 16 into 48 at
power-on, so right after provisioning 48 holds the factory value until the leader is power-cycled), and
``Torque_Enable`` (40) = 0 (else ``leader_torqued``). A read that gets no answer is ``read_failed``.

**Sampling** (``sample``): one SYNC_READ of ``Present_Position`` of ids 11–16, stamped before the request
and after the reply on the injected clock; ``prepare`` adds the mapped pose and the range check of FX-E10 —
a joint whose mapped value lies more than the handover bound beyond the follower's window (no sync glide
could close it) is ``leader_out_of_range`` with that joint. The bound is the caller's: ``teleop.
handover_bound_rad`` is the one rule (B14 C1), and this module holds no value of its own. A joint more than
``teleop.LEADER_RANGE_MARGIN_TICKS`` past the window is ``leader_out_of_range`` whatever the bound (owner
decision A: the relay would end teleop on that reading).
"""

from __future__ import annotations

from typing import NamedTuple, Optional

from edubotics_boardproto import arm_spec_gen as spec
from edubotics_boardproto import convert

from . import clock as _clock
from . import mapping
from . import teleop as T

LEADER_IDS = spec.LEADER_SERVO_IDS
FOLLOWER_IDS = spec.SERVO_IDS
_REG = {name: addr for name, (addr, _size) in spec.STS_REGISTERS.items()}
_PRESENT = spec.STS_REGISTERS["PRESENT_POSITION"]


class LeaderVerdict(NamedTuple):
    """``code`` ``ok``, ``leader_fingerprint`` (with its ``fp_code``), ``leader_torqued``,
    ``follower_on_leader_port`` or ``leader_out_of_range`` (with the ``joint``, 1–6)."""
    code: str
    fp_code: str = ""
    sid: int = 0
    register: int = 0
    read: int = 0
    expected: int = 0
    joint: int = 0


class LeaderSample(NamedTuple):
    request_mono_ns: int
    arrival_mono_ns: int
    ok_mask: int                         # bit i: servo LEADER_IDS[i] answered
    ticks: tuple                         # Present_Position per servo, None when it did not answer
    status: tuple                        # the reply's error byte per servo (0 when it did not answer)


OK = LeaderVerdict("ok")


def _fp(fp_code, sid, register=0, read=0, expected=0) -> LeaderVerdict:
    return LeaderVerdict("leader_fingerprint", fp_code, sid, register, read, expected)


def _structure(bus, sid, index, check_return_delay) -> Optional[LeaderVerdict]:
    """The provisioning checks of one servo, in order; the first that fails."""
    model = bus.read_u16(sid, _REG["MODEL_NUMBER"])
    if model is None:
        return _fp("read_failed", sid, _REG["MODEL_NUMBER"])
    if model not in spec.LEADER_ACCEPTED_MODELS:
        return _fp("model", sid, _REG["MODEL_NUMBER"], model)
    byte_checks = [("OPERATING_MODE", "mode", 0, lambda v: v == 0),
                   ("PHASE", "phase", 0, lambda v: not v & (1 << spec.PHASE_MULTITURN_BIT))]
    for name, fp_code, expected, good in byte_checks:
        reply = bus.read(sid, _REG[name], 1)
        if reply is None:
            return _fp("read_failed", sid, _REG[name])
        if not good(reply[1][0]):
            return _fp(fp_code, sid, _REG[name], reply[1][0], expected)
    lo_exp, hi_exp = spec.LEADER_WINDOWS[index]
    for name, expected in (("MIN_POSITION_LIMIT", lo_exp), ("MAX_POSITION_LIMIT", hi_exp)):
        value = bus.read_u16(sid, _REG[name])
        if value is None:
            return _fp("read_failed", sid, _REG[name])
        if abs(value - expected) > spec.FP_WINDOW_TOLERANCE_TICKS:
            return _fp("window", sid, _REG[name], value, expected)
    tail = [("RESPONSE_STATUS_LEVEL", "response_level", spec.RESPONSE_STATUS_LEVEL)]
    if check_return_delay:
        tail.insert(0, ("RETURN_DELAY", "return_delay", spec.RETURN_DELAY))
    for name, fp_code, expected in tail:
        reply = bus.read(sid, _REG[name], 1)
        if reply is None:
            return _fp("read_failed", sid, _REG[name])
        if reply[1][0] != expected:
            return _fp(fp_code, sid, _REG[name], reply[1][0], expected)
    return None


def _limp(bus, sid) -> Optional[LeaderVerdict]:
    """The three reads that make a leader structurally limp (D-B20)."""
    for name, fp_code in (("MAX_TORQUE_LIMIT", "max_torque"), ("TORQUE_LIMIT", "torque_limit_ram")):
        value = bus.read_u16(sid, _REG[name])
        if value is None:
            return _fp("read_failed", sid, _REG[name])
        if value != spec.LEADER_MAX_TORQUE:
            return _fp(fp_code, sid, _REG[name], value, spec.LEADER_MAX_TORQUE)
    reply = bus.read(sid, _REG["TORQUE_ENABLE"], 1)
    if reply is None:
        return _fp("read_failed", sid, _REG["TORQUE_ENABLE"])
    if reply[1][0] != 0:
        return LeaderVerdict("leader_torqued", "", sid, _REG["TORQUE_ENABLE"], reply[1][0], 0)
    return None


def fingerprint(bus, *, check_return_delay: bool = spec.RETURN_DELAY_CHECKED) -> LeaderVerdict:
    """Whether the leader on ``bus`` (a ``LeaderBus``) is the provisioned, structurally limp leader."""
    missing = [sid for sid in LEADER_IDS if not bus.ping(sid)]
    if missing:
        if any(bus.ping(sid) for sid in FOLLOWER_IDS):
            return LeaderVerdict("follower_on_leader_port")
        return _fp("missing", missing[0])
    for index, sid in enumerate(LEADER_IDS):
        verdict = _structure(bus, sid, index, check_return_delay)
        if verdict is not None:
            return verdict
    for sid in LEADER_IDS:
        verdict = _limp(bus, sid)
        if verdict is not None:
            return verdict
    return OK


def sample(bus, clock=_clock.SYSTEM) -> LeaderSample:
    """One SYNC_READ of the leader's positions with its two stamps."""
    request = clock.monotonic_ns()
    replies = bus.sync_read(_PRESENT[0], _PRESENT[1], LEADER_IDS)
    arrival = clock.monotonic_ns()
    ticks, status, ok_mask = [], [], 0
    for i, sid in enumerate(LEADER_IDS):
        if sid in replies:
            error, data = replies[sid]
            raw = data[0] | (data[1] << 8)
            ticks.append(-(raw & 0x7FFF) if raw & 0x8000 else raw)
            status.append(error)
            ok_mask |= 1 << i
        else:
            ticks.append(None)
            status.append(0)
    return LeaderSample(request, arrival, ok_mask, tuple(ticks), tuple(status))


def follower_window_rad(joint: int) -> tuple:
    """The follower's EEPROM window of ``joint`` (0-based) in radians, low end first."""
    a, b = (convert.tick_to_rad(t, convert.JOINT_SIGNS[joint]) for t in spec.WINDOWS[joint])
    return min(a, b), max(a, b)


def out_of_range_joint(action_q, bound_rad: float) -> int:
    """The first joint (1–6) whose mapped value lies more than ``bound_rad`` beyond the follower's window, else 0."""
    for j, q in enumerate(action_q):
        lo, hi = follower_window_rad(j)
        if q < lo - bound_rad or q > hi + bound_rad:
            return j + 1
    return 0


def prepare(bus, *, bound_rad: float, clock=_clock.SYSTEM, design: Optional[str] = None,
            check_return_delay: bool = spec.RETURN_DELAY_CHECKED):
    """The leader's part of ``teleop_prepare``: ``(verdict, sample, action_q)`` — the fingerprint, then one
    sample mapped to follower radians and its range check against the margin (``teleop.beyond_margin_joint``, first)
    and ``bound_rad`` (the handover bound). ``action_q`` is None when the sample is not whole (``verdict`` then
    ``leader_fingerprint`` / ``read_failed`` for the first servo missing)."""
    verdict = fingerprint(bus, check_return_delay=check_return_delay)
    if verdict.code != "ok":
        return verdict, None, None
    taken = sample(bus, clock)
    ticks = mapping.follower_ticks(taken.ticks, design)
    action_q = mapping.radians(ticks)
    if action_q is None:
        missing = next(sid for sid, tick in zip(LEADER_IDS, taken.ticks) if tick is None)
        return _fp("read_failed", missing, _PRESENT[0]), taken, None
    joint = T.beyond_margin_joint(ticks) or out_of_range_joint(action_q, bound_rad)
    if joint:
        return LeaderVerdict("leader_out_of_range", joint=joint), taken, action_q
    return OK, taken, action_q
