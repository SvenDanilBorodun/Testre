# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The arm link's Windows scheduling (spec B, B14 acceptance 8; revision 7, seam SB1).

With a fake ``kernel32``: the arm link calls ``SetProcessInformation(ProcessPowerThrottling)`` once with
``Version`` 1, ``ControlMask`` 0x1 | 0x4 (EXECUTION_SPEED | IGNORE_TIMER_RESOLUTION) and ``StateMask`` 0, reads both
masks back with ``GetProcessInformation`` and logs them; a refused call or a read-back that differs is logged in
English and the arm link runs on; off Windows nothing is called. The relay's MMCSS „Pro Audio" (fake ``avrt``) the
same way. Spike S11 measures what this buys on a real school PC.
"""

from __future__ import annotations

import ctypes
import os
import sys
import unittest

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
for _p in (os.path.join(_REPO, "native", "protocol"), os.path.join(_REPO, "native", "armlink")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from edubotics_armlink import __main__ as armlink_main  # noqa: E402
from edubotics_armlink import teleop  # noqa: E402


class FakeKernel32:
    """``SetProcessInformation``/``GetProcessInformation`` that record what they were given."""

    def __init__(self, set_ok=1, get_ok=1, read_back=None):
        self.calls = []
        self.set_ok, self.get_ok = set_ok, get_ok
        self.read_back = read_back                     # (control, state) the Get answers; None: what Set stored
        self.stored = (0, 0)

    def GetCurrentProcess(self):                       # noqa: N802 - the Win32 name
        self.calls.append(("GetCurrentProcess",))
        return -1

    def SetProcessInformation(self, process, cls, ref, size):  # noqa: N802
        state = ref._obj
        self.calls.append(("Set", process, cls, state.Version, state.ControlMask, state.StateMask, size))
        if self.set_ok:
            self.stored = (state.ControlMask, state.StateMask)
        return self.set_ok

    def GetProcessInformation(self, process, cls, ref, size):  # noqa: N802
        state = ref._obj
        self.calls.append(("Get", process, cls, state.Version, size))
        control, value = self.stored if self.read_back is None else self.read_back
        state.ControlMask, state.StateMask = control, value
        return self.get_ok


class FakeAvrt:
    def __init__(self, handle=1234):
        self.handle = handle
        self.calls = []

    def AvSetMmThreadCharacteristicsW(self, task, ref):  # noqa: N802
        self.calls.append(("set", task))
        return self.handle

    def AvRevertMmThreadCharacteristics(self, handle):  # noqa: N802
        self.calls.append(("revert", handle))
        return 1


class PowerThrottling(unittest.TestCase):
    def test_one_call_with_both_bits_and_state_zero_then_read_back(self):
        k = FakeKernel32()
        with self.assertLogs("edubotics_armlink.teleop", level="INFO") as logs:
            result = teleop.opt_out_of_power_throttling(kernel32=k, platform="win32")
        sets = [c for c in k.calls if c[0] == "Set"]
        size = ctypes.sizeof(ctypes.c_ulong) * 3
        self.assertEqual(sets, [("Set", -1, 4, 1, 0x1 | 0x4, 0, size)])
        self.assertEqual([c[0] for c in k.calls if c[0] in ("Set", "Get")], ["Set", "Get"])
        self.assertEqual(result, {"applied": True, "control": 0x5, "state": 0})
        self.assertIn("ControlMask 0x5 StateMask 0", "\n".join(logs.output))

    def test_a_refused_call_is_logged_and_runs_on(self):
        k = FakeKernel32(set_ok=0)
        with self.assertLogs("edubotics_armlink.teleop", level="WARNING") as logs:
            result = teleop.opt_out_of_power_throttling(kernel32=k, platform="win32")
        self.assertFalse(result["applied"])
        self.assertTrue(any("refused" in line for line in logs.output))

    def test_a_read_back_that_differs_is_logged(self):
        k = FakeKernel32(read_back=(0x1, 0x1))
        with self.assertLogs("edubotics_armlink.teleop", level="WARNING") as logs:
            teleop.opt_out_of_power_throttling(kernel32=k, platform="win32")
        self.assertTrue(any("read back" in line for line in logs.output))

    def test_a_failed_read_back_is_logged(self):
        k = FakeKernel32(get_ok=0)
        with self.assertLogs("edubotics_armlink.teleop", level="WARNING") as logs:
            result = teleop.opt_out_of_power_throttling(kernel32=k, platform="win32")
        self.assertEqual(result["control"], None)
        self.assertTrue(any("GetProcessInformation" in line for line in logs.output))

    def test_off_windows_nothing_is_called(self):
        k = FakeKernel32()
        result = teleop.opt_out_of_power_throttling(kernel32=k, platform="linux")
        self.assertEqual(k.calls, [])
        self.assertFalse(result["applied"])

    def test_main_opts_out_before_anything_else_runs(self):
        with open(armlink_main.__file__, encoding="utf-8") as fh:
            source = fh.read()
        self.assertLess(source.index("sys.setswitchinterval(SWITCH_INTERVAL_S)"),
                        source.index("teleop.opt_out_of_power_throttling()"))
        self.assertLess(source.index("teleop.opt_out_of_power_throttling()"),
                        source.index("ipc.connection_from_handle(args.ipc_handle)"))


class FineClock(unittest.TestCase):
    class Winmm:
        def __init__(self, answer=0):
            self.answer, self.asked = answer, []

        def timeBeginPeriod(self, ms):  # noqa: N802
            self.asked.append(ms)
            return self.answer

    def test_the_waits_get_a_clock_of_one_millisecond(self):
        winmm = self.Winmm()
        self.assertTrue(teleop.fine_clock(winmm, "win32"))
        self.assertEqual(winmm.asked, [1])

    def test_a_refusal_is_logged_and_runs_on(self):
        with self.assertLogs("edubotics_armlink.teleop", level="WARNING"):
            self.assertFalse(teleop.fine_clock(self.Winmm(97), "win32"))

    def test_off_windows_nothing_is_asked(self):
        winmm = self.Winmm()
        self.assertFalse(teleop.fine_clock(winmm, "linux"))
        self.assertEqual(winmm.asked, [])

    def test_main_asks_before_any_thread_waits(self):
        with open(armlink_main.__file__, encoding="utf-8") as fh:
            source = fh.read()
        self.assertLess(source.index("teleop.fine_clock()"), source.index("ipc.connection_from_handle(args.ipc_handle)"))


class Mmcss(unittest.TestCase):
    def test_the_relay_joins_pro_audio_and_leaves(self):
        avrt = FakeAvrt()
        token = teleop.mmcss_enter(avrt=avrt, platform="win32")
        self.assertEqual(avrt.calls, [("set", "Pro Audio")])
        teleop.mmcss_leave(token)
        self.assertEqual(avrt.calls[-1], ("revert", 1234))

    def test_a_refusal_is_logged_and_the_relay_runs_on(self):
        avrt = FakeAvrt(handle=0)
        with self.assertLogs("edubotics_armlink.teleop", level="WARNING"):
            self.assertIsNone(teleop.mmcss_enter(avrt=avrt, platform="win32"))

    def test_off_windows_nothing_is_called(self):
        avrt = FakeAvrt()
        self.assertIsNone(teleop.mmcss_enter(avrt=avrt, platform="darwin"))
        self.assertEqual(avrt.calls, [])


if __name__ == "__main__":
    unittest.main()
