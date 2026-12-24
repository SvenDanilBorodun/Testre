# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What a robot tier says of its arm, held to its contract (spec C, C4-08b; ``edubotics_station/arm_watch.py`` has it in
words). For the stand-in and for every real tier: ``breaches`` over the ``arm_state`` lines as they came."""

from __future__ import annotations

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "engine"))
from edubotics_station.arm_watch import WORD_S  # noqa: E402


def breaches(rows, until_s=None) -> list:
    """``rows``: ``[(when it came, the event)]`` in their order. ``until_s``: the process ended then, so to there it spoke."""
    wrong, limp, before = [], None, None
    if not rows:
        return ["it never said a word of its arm"]
    for at, row in rows:
        if not isinstance(row.get("held"), bool) or "torqued" not in row or not isinstance(row.get("follower_state"), str):
            wrong.append(f"a word without held, torqued or follower_state: {row}")
            continue
        if row["torqued"] not in (True, False, None):
            wrong.append(f"torqued is {row['torqued']!r}")
        if row["held"] and row["follower_state"] != "ok":
            wrong.append(f"it holds an arm whose follower is {row['follower_state']!r}")
        if row["torqued"] and limp and not row["held"]:
            wrong.append("it puts an arm under power that nobody holds")
        limp = limp if row["torqued"] is None else not row["torqued"]
        if before is not None and at - before > WORD_S:
            wrong.append(f"nothing for {at - before:.1f} s")
        before = at
    if until_s is not None and before is not None and until_s - before > WORD_S:
        wrong.append(f"nothing for the last {until_s - before:.1f} s")
    return wrong
