# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""When a row of the escape matrix may be green (spec C, C6-03).

For one reason alone: outside the container the attempt goes through, and inside Windows gives the very answer this wall gives.
„It did not work" is no such reason. In run 51503845431 three rows were green over an attempt that never took place: a kernel
object opened as the wrong kind (0xc0000024), a web address on a PC without a browser (1155), and a search nobody had seen
find anything. So what is neither a hole nor the wall's own answer proves nothing, and the row is a skip that says what it met.
"""

from __future__ import annotations

import pytest


class Hole(AssertionError):
    """A program got through. An open gap that is expected to fail expects this, and no broken probe passes for it."""


def judged(rows: dict, goes, refusals) -> None:
    """``rows``: name -> (the account's own answer, the program's). ``goes(answer)``: it went through."""
    able = {name: inside for name, (outside, inside) in rows.items() if goes(outside)}
    holes = {name: inside for name, inside in able.items() if goes(inside)}
    if holes:
        raise Hole(f"a program got through: {holes}")
    cannot = {name: outside for name, (outside, _) in rows.items() if name not in able}
    void = {name: inside for name, inside in able.items() if inside not in refusals}
    why = {"nothing of this kind is here": not rows, f"the account itself cannot here: {cannot}": cannot,
           f"the program met something else than the wall: {void}": void}
    if any(why.values()):
        pytest.skip("proves nothing: " + "; ".join(text for text, so in why.items() if so))


def is_ok(answer) -> bool:
    """Of a probe's ``["ok", ...]`` or ``["error", number]``."""
    return answer[0] == "ok"
