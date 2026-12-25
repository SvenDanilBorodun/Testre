#!/usr/bin/env python3
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Did the whole chain load anything whose change would not have started its job (ci.yml's ``whole-chain``)?

    python3 -I .github/scripts/loaded_modules.py <path> ...      # the paths of the decide step, in the checkout, after the run

Python leaves a compiled copy beside every module it loads, whichever process it was. In a fresh checkout those copies are the
list of what the app's processes really ran, so nobody has to keep one by hand. Red for a module outside the paths, and when there
are too few copies to say anything (somebody switched them off)."""

import subprocess
import sys
from pathlib import Path

AT_LEAST = 200                  # 268 in the first two steps alone (2026-12-25)


def loaded(root: Path) -> list:
    """The repository's own modules that have a compiled copy, as git names them."""
    tracked = set(subprocess.run(["git", "ls-files", "-z", "*.py"], cwd=root, check=True, capture_output=True, text=True).stdout.split("\0"))
    found = {(copy.parent.parent / (copy.name.split(".")[0] + ".py")).relative_to(root).as_posix() for copy in root.rglob("__pycache__/*.pyc")}
    return sorted(found & tracked)


def main(paths: list) -> int:
    modules = loaded(Path.cwd())
    left_out = [module for module in modules if not module.startswith(tuple(paths))]
    for module in left_out:
        print(f"::error title=The whole chain runs more than starts it::{module} was loaded, and a change of it does not start this job: "
              "add its folder to the paths of whole-chain (.github/workflows/ci.yml)")
    if len(modules) < AT_LEAST:
        print(f"::error::only {len(modules)} compiled modules in this checkout: this check says nothing any more")
        return 1
    print(f"{len(modules)} modules of the repository were loaded, {len(left_out)} of them outside the job's paths")
    return 1 if left_out else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
