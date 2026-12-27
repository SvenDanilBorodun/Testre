# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Teleop's rules: the handover bound, the leader's stillness and range, the relay's slope, its clock, the teleop states
and the Windows scheduling of the relay (spec B, B14; main spec §8.3, §8.5; appendix protocol §5.4–§5.6).

**The handover bound** (revision 10, C1) is ONE rule, ``handover_bound_rad(accel, tracker_on)``: 0.30 rad while
TELEOP's ``Acceleration`` is 50 or the board's tracker is on; 0.10 rad otherwise. It is total and fails strict:
0.30 rad only for ``accel == 50`` as an int or ``tracker_on is True``; any other input — 254, another register
value, a float, a string, ``None``, an unknown features bit — gives 0.10 rad, so no input ever loosens it. Every
bound of the handover reads it: ``teleop_on``'s two proximity checks (before the board is asked, and of the first setpoint) and PREPARE's ``leader_out_of_range``
(``leader.prepare`` takes the bound from its caller and holds none of its own). ``ACCELERATION_TELEOP`` is the arm
link's copy of the compiled register table, which the ``ARM_SPEC`` hash proves equal on the board.

**The leader's stillness** (C2): PREPARE reads the mapped leader ``PREPARE_READS`` (20) times at the relay's 10 ms
period and reports per joint |mean of the newest three − mean of the oldest three| over the shortest time they can be apart
(``leader_speed_rad_s``): an end-to-end estimate, which uniform ±1-tick noise keeps at ≤ 0.018 rad/s where
consecutive differences would read 0.3. The engine plans the sync glide only from a still leader (its bar and wait
are spec C's, ASSUMPTIONS until B17's X12).

**Ages.** A program that stood still for a moment finds answers in its ports that are older than that moment, and fetches
them now. So whatever decides about motion counts an age from the earliest instant its reading can stem from, never from
when it was fetched: a leader's from its QUESTION (``request_mono_ns``; the relay's slope too), a STATE's from the board's
own time (``clock.BoardClock``), a PREPARE's from its first question. ``teleop_on`` asks once more in the hold that sends.
Two readings of the leader are at least ``request`` of the later − ``arrival`` of the earlier apart, so its speed is never
said to be lower than it is.

**The leader's range** (owner decision A, 2026-12-13): a whole leader reading in which a joint, mapped by the
window-centre rule (``mapping.py``), lies more than ``LEADER_RANGE_MARGIN_TICKS`` (10°) past the follower's window is
``leader_out_of_range`` with the first such joint (``beyond_margin_joint``): PREPARE refuses it, and while PREPARED or
ON it ends teleop LOST and nothing is sent for it. Up to the margin the reading is relayed and the follower-window
clamp holds a window end.

**The relay's slope** (MD1/MD6): with the board's tracker on (HELLO_ACK ``features`` bit 0, re-read in every
session) the relay sends ``v_ff = VFF_EMA·v_ff + (1 − VFF_EMA)·Δtick/Δt`` of its commanded ticks, with no span; with
it off ``v_ff`` is 0 and the board writes the reading as it is. ``convert.setpoint_frame`` falls back to a rest frame
for a slope the board's R1/R4 would refuse.

**The relay's clock** (C3): ``TimerTick`` — every ``RELAY_PERIOD_S`` on the PC's monotonic clock, on an absolute
grid that skips the cycles an overrun covered (ros2_control's ``sleep_for_periodic_cycle``: never a burst to catch
up) — or ``StateTick``, one read per board STATE received, so a free-running PC timer cannot drift in phase against
the board's 100 Hz cycle and leave one cycle with two frames and the next with none in its latest-wins inbox.
``RELAY_TICK`` ships ``timer`` until B17's X12 names the one that passes reviewer E's bar (OD-E4: a one-line change).

**Windows** (revision 7, seam SB1): ``opt_out_of_power_throttling`` sets ``ProcessPowerThrottling`` with
``ControlMask`` = EXECUTION_SPEED | IGNORE_TIMER_RESOLUTION and ``StateMask`` 0 (the process is never EcoQoS and its
timers are never coarsened, whatever window its parent owns), reads both masks back and logs them; ``fine_clock``
asks for waits on a clock of 1 ms; ``mmcss`` puts
the relay thread into the MMCSS task „Pro Audio". All are no-ops elsewhere and never stop the arm link: a refusal
is logged in English (spike S11 decides whether that is enough).
"""

from __future__ import annotations

import logging
import sys
import threading
from typing import Optional

from edubotics_boardproto import _generated as G
from edubotics_boardproto import arm_spec_gen as spec

log = logging.getLogger("edubotics_armlink.teleop")

# ── the handover (C1) ────────────────────────────────────────────────────────
ACCELERATION_TELEOP = spec.ACCELERATION_TELEOP     # the arm link's copy of the TELEOP register cell
LOOSE_ACCELERATION = 50                            # the register value whose step the loose bound is sized for


def handover_bound_rad(accel, tracker_on) -> float:
    """The largest |follower − mapped leader| per joint at which teleop may start (see the module docstring)."""
    if (type(accel) is int and accel == LOOSE_ACCELERATION) or tracker_on is True:
        return 0.30
    return 0.10


def current_bound_rad(tracker_on) -> float:
    """The bound in force: the arm link's copy of TELEOP's register and the session's tracker bit."""
    return handover_bound_rad(ACCELERATION_TELEOP, tracker_on)


# ── teleop's states (main spec §8.3) ─────────────────────────────────────────
OFF, PREPARED, ON, LOST = "off", "prepared", "on", "lost"
STATE_NUMBER = {OFF: G.ENUMS["teleop_state"]["off"], PREPARED: G.ENUMS["teleop_state"]["prepared"],
                ON: G.ENUMS["teleop_state"]["on"], LOST: G.ENUMS["teleop_state"]["lost"]}
STATE_NAME = {number: name for name, number in STATE_NUMBER.items()}
RELAYING = (PREPARED, ON)                          # the states in which the leader is read

PREPARE_READS = 20                                 # C2: the reads after the fingerprint
PREPARE_PERIOD_S = 0.010
PREPARE_MAX_AGE_S = 10.0                           # teleop_on refuses an older PREPARE (FX-C12)
FRESH_S = 0.050                                    # the follower STATE and the leader sample teleop_on judges
FRESH_WITHIN_S = 0.25                              # … and how long it waits for them: a busy Mac's oldest was 0.112 s
STILL_WINDOW = 3                                   # C2: the newest and the oldest three readings
# Owner decision A, 2026-12-13: the leader's end stops sit at a window end + about 3°, so a healthy leader never
# reaches this margin; a reading beyond it is a corrupt value or a leader past its stops.
LEADER_RANGE_MARGIN_TICKS = round(10 / 360 * spec.TICKS_PER_REV)   # 114 ticks = 10°

# The latch → the code teleop reports LOST with, most specific first (main spec §8.3; appendix protocol §5.5).
LATCH_CODES = (
    ("collision", "collision"),
    ("stop_key", "stop_key"),
    ("runaway", "runaway_torque_off"),
    ("tracking_stop", "tracking_stop"),
    ("servo_torque_lost", "servo_torque_lost"),
    ("bus_fault", "bus_fault"),
    ("restart_hold", "restart_hold"),
    ("idle_torque_off", "idle_torque_off"),
    ("teleop_lost", "teleop_lost"),
    ("link_lost", "link_lost"),
    ("setpoint_lost", "setpoint_lost"),
)
# The latches the board's heartbeat watchdog sets: when the engine was silent, that silence is their cause.
WATCHDOG_LATCHES = frozenset({"teleop_lost", "link_lost", "setpoint_lost"})
_LATCH_BIT = {name: 1 << bit for name, bit in G.BITS["latch"].items()}


def lost_code(new_bits: int, engine_silent: bool) -> Optional[str]:
    """The code teleop ends LOST with for latch bits newly set in a STATE (None: none of ours)."""
    for latch, code in LATCH_CODES:
        if new_bits & _LATCH_BIT[latch]:
            return "engine_silent" if engine_silent and latch in WATCHDOG_LATCHES else code
    return None


def latch_mask(names) -> int:
    """CLEAR_LATCH's mask of latch names (``bus_fault`` has no key and is never cleared by it)."""
    mask = 0
    for name in names:
        mask |= _LATCH_BIT[name]
    return mask


# ── the leader's range (owner decision A) ────────────────────────────────────
def beyond_margin_joint(follower_ticks) -> int:
    """The first joint (1–6) whose mapped leader tick lies more than ``LEADER_RANGE_MARGIN_TICKS`` past the follower's
    window, else 0."""
    for joint, tick in enumerate(follower_ticks):
        lo, hi = spec.WINDOWS[joint]
        if tick < lo - LEADER_RANGE_MARGIN_TICKS or tick > hi + LEADER_RANGE_MARGIN_TICKS:
            return joint + 1
    return 0


# ── the leader's stillness (C2) ──────────────────────────────────────────────
def leader_speed_rad_s(times_s, readings) -> list:
    """Per joint |mean of the newest three readings − mean of the oldest three| / the shortest time they can be apart
    (rad/s). ``times_s``: ``(asked, answered)`` of each reading; the pose was true at some instant between the two."""
    if len(readings) < 2 * STILL_WINDOW or len(times_s) != len(readings):
        raise ValueError(f"the estimate needs at least {2 * STILL_WINDOW} readings with their times")
    n = STILL_WINDOW
    dt = sum(asked for asked, _ in times_s[-n:]) / n - sum(answered for _, answered in times_s[:n]) / n
    if dt <= 0:
        raise ValueError("the readings' times do not move forward")
    joints = len(readings[0])
    return [abs(sum(r[j] for r in readings[-n:]) / n - sum(r[j] for r in readings[:n]) / n) / dt
            for j in range(joints)]


# ── the relay's slope (MD1/MD6) ──────────────────────────────────────────────
VFF_EMA = 0.5                                      # compiled; X12 re-tunes it (0.25 halves the jitter at rest)


class SlopeEma:
    """The EMA of the relay's commanded ticks per second, per joint; ``reset`` at every TELEOP entry."""

    def __init__(self, weight: float = VFF_EMA):
        self.weight = weight
        self.reset()

    def reset(self) -> None:
        self._prev = None
        self.v = [0.0] * len(spec.JOINT_SIGNS)

    def update(self, ticks, t_ns: int) -> list:
        """The slope after one more reading (``ticks`` commanded at ``t_ns``); 0 until a second one."""
        if self._prev is not None:
            prev_ticks, prev_t = self._prev
            dt = (t_ns - prev_t) / 1e9
            if dt > 0:
                self.v = [self.weight * v + (1.0 - self.weight) * (b - a) / dt
                          for v, a, b in zip(self.v, prev_ticks, ticks)]
        self._prev = (list(ticks), t_ns)
        return list(self.v)


def slope_rad_s(v_ticks_s) -> list:
    """Ticks per second → radians per second in follower joint order (the signs included)."""
    return [v * spec.RAD_PER_TICK * sign for v, sign in zip(v_ticks_s, spec.JOINT_SIGNS)]


def tracker_on(hello_ack: Optional[dict]) -> bool:
    """The session's HELLO_ACK ``features`` bit 0 (False without a session)."""
    return bool(hello_ack is not None and hello_ack.get("features", 0) & (1 << G.BITS["features"]["tracker"]))


# ── the relay's clock (C3) ───────────────────────────────────────────────────
RELAY_PERIOD_S = 0.010
RELAY_TICK = "timer"                               # OD-E4: X12 measures both, O8.json names the one that ships
STATE_TICK_WAIT_S = 0.05                           # a StateTick that hears no STATE for this long ticks nothing
_NS_PER_S = 1_000_000_000


class TimerTick:
    """Every ``period_s`` on an absolute grid; an overrun skips the slots it covered (never a burst)."""

    name = "timer"

    def __init__(self, period_s: float = RELAY_PERIOD_S):
        self.period_ns = int(round(period_s * _NS_PER_S))
        self.next_ns: Optional[int] = None
        self.skipped = 0

    def due(self, now_ns: int) -> bool:
        if self.next_ns is None:
            self.next_ns = now_ns
        if now_ns < self.next_ns:
            return False
        late = (now_ns - self.next_ns) // self.period_ns
        self.skipped += late
        self.next_ns += (late + 1) * self.period_ns
        return True

    def on_state(self) -> None:
        pass

    def wait(self, clock, stop: threading.Event) -> None:
        """Sleep until the next slot (the platform's precise sleep: CPython ≥ 3.11 uses a high-resolution
        waitable timer on Windows 10+, ``clock_nanosleep`` on Linux)."""
        now = clock.monotonic_ns()
        if self.next_ns is not None and self.next_ns > now:
            clock.sleep((self.next_ns - now) / _NS_PER_S)


class StateTick:
    """One tick per board STATE received (coalesced: two STATEs before the relay ran make one tick)."""

    name = "state"

    def __init__(self):
        self._pending = 0
        self._event = threading.Event()
        self.coalesced = 0

    def on_state(self) -> None:
        if self._pending:
            self.coalesced += 1
        self._pending = 1
        self._event.set()

    def due(self, now_ns: int) -> bool:
        if not self._pending:
            return False
        self._pending = 0
        return True

    def wait(self, clock, stop: threading.Event) -> None:
        self._event.wait(STATE_TICK_WAIT_S)
        self._event.clear()


def make_tick(name: str = RELAY_TICK):
    if name == "timer":
        return TimerTick()
    if name == "state":
        return StateTick()
    raise ValueError(f"relay tick {name!r}: 'timer' or 'state'")


# ── Windows scheduling (revision 7, seam SB1) ────────────────────────────────
PROCESS_POWER_THROTTLING = 4                       # PROCESS_INFORMATION_CLASS ProcessPowerThrottling
POWER_THROTTLING_CURRENT_VERSION = 1
POWER_THROTTLING_EXECUTION_SPEED = 0x1
POWER_THROTTLING_IGNORE_TIMER_RESOLUTION = 0x4
POWER_THROTTLING_CONTROL = POWER_THROTTLING_EXECUTION_SPEED | POWER_THROTTLING_IGNORE_TIMER_RESOLUTION
MMCSS_TASK = "Pro Audio"


def _last_error():
    """``GetLastError`` of the calling thread (Windows only; None elsewhere, where only tests call these)."""
    import ctypes  # noqa: PLC0415

    return ctypes.get_last_error() if hasattr(ctypes, "get_last_error") else None


def _throttling_struct():
    import ctypes  # noqa: PLC0415 - only where it is used

    class ProcessPowerThrottlingState(ctypes.Structure):
        _fields_ = [("Version", ctypes.c_ulong), ("ControlMask", ctypes.c_ulong), ("StateMask", ctypes.c_ulong)]

    return ctypes, ProcessPowerThrottlingState


def opt_out_of_power_throttling(kernel32=None, platform: str = sys.platform) -> dict:
    """Keep this process out of EcoQoS and its timer requests honoured (see the module docstring). Returns what
    happened; never raises."""
    if platform != "win32":
        return {"applied": False, "reason": "not windows"}
    try:
        ctypes, State = _throttling_struct()
        if kernel32 is None:
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        process = kernel32.GetCurrentProcess()
        wanted = State(POWER_THROTTLING_CURRENT_VERSION, POWER_THROTTLING_CONTROL, 0)
        ok = kernel32.SetProcessInformation(process, PROCESS_POWER_THROTTLING, ctypes.byref(wanted),
                                            ctypes.sizeof(wanted))
        if not ok:
            log.warning("SetProcessInformation(ProcessPowerThrottling) was refused (error %s); running on",
                        _last_error())
        back = State(POWER_THROTTLING_CURRENT_VERSION, 0, 0)
        read = kernel32.GetProcessInformation(process, PROCESS_POWER_THROTTLING, ctypes.byref(back),
                                              ctypes.sizeof(back))
        if not read:
            log.warning("GetProcessInformation(ProcessPowerThrottling) was refused (error %s); running on",
                        _last_error())
            return {"applied": bool(ok), "control": None, "state": None}
        log.info("power throttling: ControlMask %#x StateMask %#x", back.ControlMask, back.StateMask)
        if back.ControlMask & POWER_THROTTLING_CONTROL != POWER_THROTTLING_CONTROL or back.StateMask:
            log.warning("power throttling read back ControlMask %#x StateMask %#x, not ControlMask %#x StateMask 0; "
                        "running on", back.ControlMask, back.StateMask, POWER_THROTTLING_CONTROL)
        return {"applied": bool(ok), "control": back.ControlMask, "state": back.StateMask}
    except Exception as exc:  # noqa: BLE001 - scheduling never stops the arm link
        log.warning("power throttling could not be set (%s: %s); running on", type(exc).__name__, exc)
        return {"applied": False, "reason": type(exc).__name__}


def fine_clock(winmm=None, platform: str = sys.platform) -> bool:
    """The waits of this process that are not ``time.sleep`` (a condition's, Python's for its own lock) end on a clock of
    1 ms, not of 15.6: Windows gives it to whoever asks. Never raises."""
    if platform != "win32":
        return False
    try:
        if winmm is None:
            import ctypes  # noqa: PLC0415 - only where it is used

            winmm = ctypes.WinDLL("winmm")
        given = winmm.timeBeginPeriod(1) == 0
    except Exception as exc:  # noqa: BLE001 - scheduling never stops the arm link
        log.warning("the clock of 1 ms could not be asked for (%s: %s); running on", type(exc).__name__, exc)
        return False
    if not given:
        log.warning("timeBeginPeriod(1) was refused; running on")
    return given


def mmcss_enter(task: str = MMCSS_TASK, avrt=None, platform: str = sys.platform):
    """The calling thread joins the MMCSS task ``task``; its handle (for ``mmcss_leave``) or None. Never raises."""
    if platform != "win32":
        return None
    try:
        import ctypes  # noqa: PLC0415
        from ctypes import wintypes  # noqa: PLC0415

        if avrt is None:
            avrt = ctypes.WinDLL("avrt", use_last_error=True)
            avrt.AvSetMmThreadCharacteristicsW.restype = ctypes.c_void_p
            avrt.AvSetMmThreadCharacteristicsW.argtypes = [ctypes.c_wchar_p, ctypes.POINTER(wintypes.DWORD)]
            avrt.AvRevertMmThreadCharacteristics.argtypes = [ctypes.c_void_p]
        index = wintypes.DWORD(0)
        handle = avrt.AvSetMmThreadCharacteristicsW(task, ctypes.byref(index))
        if not handle:
            log.warning("MMCSS task %r was refused (error %s); the relay runs at its normal priority", task,
                        _last_error())
            return None
        log.info("the relay thread runs in the MMCSS task %r", task)
        return (avrt, handle)
    except Exception as exc:  # noqa: BLE001 - scheduling never stops the relay
        log.warning("MMCSS could not be entered (%s: %s)", type(exc).__name__, exc)
        return None


def mmcss_leave(token) -> None:
    if token is None:
        return
    avrt, handle = token
    try:
        avrt.AvRevertMmThreadCharacteristics(handle)
    except Exception as exc:  # noqa: BLE001
        log.warning("MMCSS could not be left (%s)", type(exc).__name__)
