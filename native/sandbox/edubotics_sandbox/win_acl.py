# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What the container may read of the app (spec C, C6-03 item 1): the sandbox's own folder, and nothing else of it.

A contained process reads a file only where the access list names its package SID (or ALL APPLICATION PACKAGES, which stands
on Program Files, is missing under ``%LOCALAPPDATA%`` and is taken off hardened PCs, so it is never relied on). Both
installers write that one entry on the ONE folder, which hands it down to all in it, once and for every account: the
container's name is one constant.

    python -X utf8 -I -m edubotics_sandbox.win_acl --grant-runtime <the sandbox's folder>
"""

from __future__ import annotations

import os
import sys

from edubotics_proc import spawn
from edubotics_proc.sandbox import package_sid


def grant_runtime(folder) -> None:
    """Read and execute for the container on ``folder`` and all in it, by Windows' own tool. ``OSError`` with its words when it does not."""
    icacls = spawn.spawn_child([os.path.join(os.environ["SYSTEMROOT"], "System32", "icacls.exe"), os.path.abspath(folder),
                                "/grant:r", f"*{package_sid()}:(OI)(CI)RX", "/Q"])
    out, errors = icacls.communicate()
    if icacls.returncode:
        raise OSError((out + errors).decode("utf-8", "replace").strip())


def main(argv: list[str]) -> int:
    if len(argv) != 2 or argv[0] != "--grant-runtime":
        print("usage: python -m edubotics_sandbox.win_acl --grant-runtime <folder>", file=sys.stderr)
        return 2
    try:
        grant_runtime(argv[1])
    except OSError as error:
        print(f"the sandbox's folder could not be shared with its container: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
