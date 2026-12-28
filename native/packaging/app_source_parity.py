# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Is this app what HEAD says (spec C, C7-01)? For a stage, and for an app that was installed.

    <Python 3.13> -I app_source_parity.py <app folder>

Every source file by its bytes, the bytecode by the source it was made of, and nothing beside what ``edubotics_sources.SHIPPED``
names: no test, no development double, no file somebody left there. Exit codes: 0 the same; 1 not (each difference on a line)."""

from __future__ import annotations

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import stage_app  # noqa: E402


def main(argv=None) -> int:
    (folder,) = sys.argv[1:] if argv is None else argv
    found = stage_app.differences(Path(folder).resolve())
    for line in found:
        print(line)
    print(f"app_source_parity: {len(found)} differences from HEAD")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
