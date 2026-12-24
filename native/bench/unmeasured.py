# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What nobody has measured yet: the constants the firmware runs on, and the bars its bench programs judge by, that wait
for a bench (spec B, B09).

``unmeasured.json`` lists each with its file, its value, why it is that value today, and the bench that measures it.
An entry goes when its bench record is signed off (``signoffs/``), never before; a constant whose value changes
changes here too (``test_native_unmeasured.py``). A release that would reach a school (spec B's B10 signing, spec
C's C7-01 installer) asks ``is_empty`` and refuses while anything is left.

    python native/bench/unmeasured.py        (prints the list; exit code 0 only when it is empty)
"""

from __future__ import annotations

import json
import os
import sys

PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "unmeasured.json")
KEYS = {"constant", "file", "value", "why", "bench"}


def entries(path=PATH):
    """The list. A file that is missing or is not such a list raises: it is never an empty list."""
    with open(path, encoding="utf-8") as fh:
        found = json.load(fh)
    if not isinstance(found, list) or not all(isinstance(e, dict) and set(e) == KEYS for e in found):
        raise ValueError(f"{path} is not a list of {sorted(KEYS)}")
    return found


def is_empty(path=PATH):
    return not entries(path)


def main():
    left = entries()
    for e in left:
        print(f"{e['constant']} = {json.dumps(e['value'])}  ({e['bench']}; {e['file']})\n    {e['why']}")
    print(f"{len(left)} values wait for a bench")
    return 1 if left else 0


if __name__ == "__main__":
    sys.exit(main())
