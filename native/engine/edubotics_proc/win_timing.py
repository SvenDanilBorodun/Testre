# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The Windows timer settings of a process with a periodic duty (spec C, C4-04; main file S11, risk K2).

``apply()`` is called at the start of the robot tier and of the capture process (C4-05, C4-10; the arm link sets
its own, spec B §8.2). It is a no-op elsewhere. On Windows, per process (Microsoft, "SetProcessInformation" and
"Quality of Service"):

* ``timeBeginPeriod(1)``: every wait that is not ``time.sleep`` (``Condition.wait`` with a timeout, lock and
  socket timeouts) follows the PROCESS's timer resolution, 15.6 ms by default; ``time.sleep`` is a
  high-resolution waitable timer on CPython 3.13 already, and the runtime paces its timers with it alone (R11).
* ``SetProcessInformation(ProcessPowerThrottling)`` with ``ControlMask = EXECUTION_SPEED | IGNORE_TIMER_RESOLUTION``
  and ``StateMask = 0``: explicit HighQoS, and timer-resolution requests always honoured. Windows 11 classifies a
  process that descends from a window-owning one by that window's state (minimised or occluded: Low QoS, and it
  may ignore the process's timer-resolution request); the robot tier and the capture process descend from the
  host window.

``read_back()`` answers what the system reports for this process: the throttling state
(``GetProcessInformation``) and the current timer resolution (``NtQueryTimerResolution``, in 100 ns units).
"""

from __future__ import annotations

import sys

PROCESS_POWER_THROTTLING = 4                     # PROCESS_INFORMATION_CLASS::ProcessPowerThrottling
POWER_THROTTLING_CURRENT_VERSION = 1
POWER_THROTTLING_EXECUTION_SPEED = 0x1
POWER_THROTTLING_IGNORE_TIMER_RESOLUTION = 0x4
CONTROL_MASK = POWER_THROTTLING_EXECUTION_SPEED | POWER_THROTTLING_IGNORE_TIMER_RESOLUTION
TIMER_PERIOD_MS = 1


def _state_type():
    """``PROCESS_POWER_THROTTLING_STATE``: three ``ULONG``, 32 bits on Windows (LLP64) - ``c_uint32``, never
    ``c_ulong``, so the layout is Windows' also where a long has 64 bits (the simulation of the tests)."""
    import ctypes

    class PowerThrottlingState(ctypes.Structure):
        _fields_ = [("Version", ctypes.c_uint32), ("ControlMask", ctypes.c_uint32), ("StateMask", ctypes.c_uint32)]
    return PowerThrottlingState


def apply() -> dict:
    """Set the process's timer resolution and power throttling (Windows); answer what was set."""
    if sys.platform != "win32":
        return {"applied": False, "reason": f"not Windows ({sys.platform})"}
    import ctypes
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    winmm = ctypes.WinDLL("winmm")
    if winmm.timeBeginPeriod(TIMER_PERIOD_MS) != 0:
        raise OSError("timeBeginPeriod(1) was refused (TIMERR_NOCANDO)")
    state = _state_type()(POWER_THROTTLING_CURRENT_VERSION, CONTROL_MASK, 0)
    kernel32.GetCurrentProcess.restype = ctypes.c_void_p
    if not kernel32.SetProcessInformation(ctypes.c_void_p(kernel32.GetCurrentProcess()), PROCESS_POWER_THROTTLING,
                                          ctypes.byref(state), ctypes.sizeof(state)):
        raise ctypes.WinError(ctypes.get_last_error())
    return {"applied": True, "timer_period_ms": TIMER_PERIOD_MS, "control_mask": CONTROL_MASK, "state_mask": 0}


def read_back() -> dict:
    """What Windows reports for this process now: the throttling masks and the timer resolution."""
    if sys.platform != "win32":
        return {"read": False, "reason": f"not Windows ({sys.platform})"}
    import ctypes
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    state = _state_type()(POWER_THROTTLING_CURRENT_VERSION, 0, 0)
    kernel32.GetCurrentProcess.restype = ctypes.c_void_p
    if not kernel32.GetProcessInformation(ctypes.c_void_p(kernel32.GetCurrentProcess()), PROCESS_POWER_THROTTLING,
                                          ctypes.byref(state), ctypes.sizeof(state)):
        raise ctypes.WinError(ctypes.get_last_error())
    minimum, maximum, current = ctypes.c_uint32(), ctypes.c_uint32(), ctypes.c_uint32()
    status = ctypes.WinDLL("ntdll").NtQueryTimerResolution(ctypes.byref(minimum), ctypes.byref(maximum),
                                                           ctypes.byref(current))
    if status != 0:
        raise OSError(f"NtQueryTimerResolution failed with NTSTATUS {status:#x}")
    return {"read": True, "control_mask": state.ControlMask, "state_mask": state.StateMask,
            "timer_resolution_100ns": current.value, "coarsest_100ns": minimum.value, "finest_100ns": maximum.value}
