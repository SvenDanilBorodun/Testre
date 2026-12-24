# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The first lines of a Python program in the container (spec C, C6-03 items 5 and 6), then today's launcher, unchanged.

    python.exe -I -X utf8 -u <sandbox>\\runner\\student_start.py <run_dir> <breakpoint handle>

Windows points a contained process's temp folder at the container's own, which all programs of the account share. Here it
becomes the run's folder: for this interpreter, for Windows' own look-up (TMP, TEMP), and for the Pythons the program
starts (TMPDIR, which Windows does not rewrite). The breakpoint pipe comes as a Windows handle; ``student_main`` reads a
descriptor.

This is convenience for an honest program, no part of the wall: a program may undo all of it.
"""

from __future__ import annotations

import msvcrt
import os
import runpy
import sys
import tempfile


def main(argv: list[str]) -> None:
    run_dir, breakpoints = argv[1:3]
    os.environ.update(TMPDIR=run_dir, TEMP=run_dir, TMP=run_dir)
    tempfile.tempdir = run_dir
    launcher = os.path.join(os.path.dirname(os.path.abspath(__file__)), "student_main.py")
    sys.argv = [launcher, run_dir, str(msvcrt.open_osfhandle(int(breakpoints), os.O_RDONLY))]
    runpy.run_path(launcher, run_name="__main__")


if __name__ == "__main__":
    main(sys.argv)
