# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The capture process as the station's supervisor starts it (spec C, C4-10; ``supervisor.Supervisor``'s docstring).

It runs on the interpreter ``stage_base.ps1`` puts beside the station's own, whose path holds the one OpenCV that opens
cameras. Where there is none (a development checkout) it runs on this one, finds the engine's OpenCV and says that it can open
no camera: it judges that itself (``edubotics_capture.opencv``)."""

from __future__ import annotations

from pathlib import Path
import sys

from edubotics_proc import spawn

FOLDER = "python-capture"


def interpreter() -> str:
    staged = Path(sys.executable).parents[1] / FOLDER / "python.exe"
    return str(staged) if staged.is_file() else spawn.python_argv()[0]


class Capture:
    def argv(self, control: int, pictures: int) -> list[str]:
        """``control``: its end of the control channel; ``pictures``: the writing end of the previews' pipe."""
        return [interpreter(), *spawn.python_argv("-m", "edubotics_capture", "--control", str(control),
                                                  "--pictures", str(pictures))[1:]]
