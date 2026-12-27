# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What an installation did and how long each part of it took (spec C, C7-01): ``python read_setup_log.py <Inno Setup's log>``. The log has five
lines for each of twenty-five thousand files; this prints the others."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
import sys

OF_A_FILE = ("-- File entry --", "Dest filename:", "Time stamp of our file:", "Installing the file.", "Successfully installed the file.",
             "Creating directory:", "Dest file exists.", "Dest file is protected", "Non-default bitness", "Version of our file:", "Installing into")
WIDTH = len("2026-12-27 22:10:01.123   ")


def main() -> int:
    marks: dict = {}
    count = 0
    for line in Path(sys.argv[1]).read_text("utf-8-sig", "replace").splitlines():
        when, text = line[:WIDTH].strip(), line[WIDTH:].strip()
        try:
            moment = datetime.strptime(when, "%Y-%m-%d %H:%M:%S.%f")
        except ValueError:                       # the second line of a message
            print("    " + line)
            continue
        marks.setdefault("begun", moment)
        marks["ended"] = moment
        if text == OF_A_FILE[0]:
            count += 1
            marks.setdefault("first file", moment)
        if text.startswith("Successfully installed the file"):
            marks["last file"] = moment
        for module in ("edubotics_proc.kit_calib", "edubotics_sandbox.win_acl", "edubotics_host.selftest"):
            if text.startswith(module):
                marks[module] = moment
        if not text.startswith(OF_A_FILE):
            print(line)

    def seconds(first: str, last: str) -> str:
        return f"{(marks[last] - marks[first]).total_seconds():.1f} s" if first in marks and last in marks else "-"
    print(f"\n{count} files unpacked in {seconds('first file', 'last file')}; from the last file to the end of the self-test "
          f"{seconds('last file', 'edubotics_host.selftest')}; the whole installation {seconds('begun', 'ended')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
