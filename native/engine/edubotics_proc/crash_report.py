# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""No picture of a classroom in a crash report (spec C, C4-10). The standard library only.

Windows adds a program's memory to the report of its crash, and a school may send those on. The capture process, the robot
tier and the station hold pictures of the cameras while a lesson runs, the Daten sidecar the videos of the ones before: each
calls this at its start."""

from __future__ import annotations

import sys


def keep_memory_out() -> None:
    if sys.platform == "win32":
        import ctypes

        ctypes.WinDLL("kernel32").WerSetFlags(1)             # WER_FAULT_REPORTING_FLAG_NOHEAP
