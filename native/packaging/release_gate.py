# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What holds back an app that would reach a school (spec C, C7-01).

    <python> -I release_gate.py <tag>

``build.ps1`` asks it before it does anything, whenever the build is one of a tag. A trial may lack all of this and says so of
itself: it is never offered to anybody. Exit codes: 0 nothing holds it back; 1 every reason, a line each."""

from __future__ import annotations

import os
from pathlib import Path
import sys

NATIVE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(NATIVE / "bench"), str(NATIVE / "packaging")]
import fetch_firmware  # noqa: E402
import unmeasured  # noqa: E402

VERSION_FILE = NATIVE.parent / "VERSION"
OF_THE_PAGE = ("REACT_APP_CLOUD_API_URL", "REACT_APP_SUPABASE_URL", "REACT_APP_SUPABASE_ANON_KEY")
PLACEHOLDER = "ci.test"                      # what native-build.yml gives the page of a trial


def reasons(tag: str, environ) -> list[str]:
    found = []
    version = VERSION_FILE.read_text("ascii").strip()
    if tag != f"v{version}":
        found.append(f"the tag is {tag} and VERSION says {version}")
    if left := unmeasured.entries():
        found.append(f"{len(left)} values wait for the bench (native/bench/unmeasured.json), the first is {left[0]['constant']}")
    try:
        build = fetch_firmware.pinned()
        if build is None:
            found.append("firmware.pin is none: the app would carry no firmware for the board")
        else:
            fetch_firmware.manifest(build)
    except (fetch_firmware.Refused, OSError, ValueError) as error:
        found.append(str(error))
    for name in OF_THE_PAGE:
        if not environ.get(name) or PLACEHOLDER in environ[name]:
            found.append(f"{name} is not set: the page would find no cloud")
    return found


def main(argv=None) -> int:
    (tag,) = sys.argv[1:] if argv is None else argv
    found = reasons(tag, os.environ)
    for reason in found:
        print(f"release_gate: {reason}", file=sys.stderr)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
