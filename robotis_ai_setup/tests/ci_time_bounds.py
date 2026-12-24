# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The one form in which a time bound of CI names its worst measured time, and its reader.

Owner rule 2026-12-13 (D-20261213-no-tight-budgets): a bound is at least twice the worst time measured on the
slowest runner. The comment beside the bound (on its line, or straight above it) says „the worst measured is
1 246 s (run 51546821159)". Used by test_ci_time_bounds.py and test_native_proof_workflow.py.
"""

from __future__ import annotations

import re

WORST = r"the worst measured is (\d[\d ]*) s \(run (\d{11})"


def seconds(words: str) -> int:
    return int(words.replace(" ", ""))


def comment_beside(text: str, at: int) -> str:
    """The comment on line ``at`` (from 0) and the block straight above it, as one line."""
    lines = text.splitlines()
    block = [lines[at].partition(" #")[2].strip()]
    while at and lines[at - 1].strip().startswith("#"):
        at -= 1
        block.insert(0, lines[at].strip().lstrip("# "))
    return " ".join(block).strip()


def worst_s(comment: str) -> int | None:
    """The worst measured seconds a comment names; None when it names none, or no run."""
    said = re.search(WORST, comment)
    return seconds(said.group(1)) if said else None
