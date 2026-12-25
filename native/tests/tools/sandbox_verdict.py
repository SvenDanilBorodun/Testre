# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""When a row of the escape matrix may be green (spec C, C6-03).

For one reason alone: outside the container the attempt goes through, and inside Windows gives the very answer this wall gives.
„It did not work" is no such reason. In run 51503845431 three rows were green over an attempt that never took place: a kernel
object opened as the wrong kind (0xc0000024), a web address on a PC without a browser (1155), and a search nobody had seen
find anything. So what is neither a hole nor the wall's own answer proves nothing, and the row is a skip that says what it met.
A gap the owner has accepted is the other way round (``open_by_decision``).
"""

from __future__ import annotations

import collections
import heapq
import itertools
import random
import re
import time
from typing import Optional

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


def open_by_decision(rows: dict, goes) -> None:
    """For a gap the owner has accepted. Green is no wall here: it says that the program DOES get through, wherever the account
    does. Any other answer is red, because then the papers say something that is no longer so."""
    able = {name: inside for name, (outside, inside) in rows.items() if goes(outside)}
    shut = {name: inside for name, inside in able.items() if not goes(inside)}
    assert not shut, f"the program does not get through any more, or the attempt is broken: {shut}"
    if not rows or len(able) < len(rows):
        pytest.skip(f"proves nothing: {'the account itself cannot here: ' + str(rows) if rows else 'nothing of this kind is here'}")


def is_ok(answer) -> bool:
    """Of a probe's ``["ok", ...]`` or ``["error", number]``."""
    return answer[0] == "ok"


def object_of(place: str) -> tuple[int, str]:
    """A place of the search (``D path``, ``K hive|path``) as Windows' own calls ask for its access list: the kind of object, a
    file or a registry key, and its name."""
    kind, name = place.split(" ", 1)
    if kind == "D":
        return 1, name
    hive, path = name.split("|", 1)
    return 4, {"HKEY_LOCAL_MACHINE": "MACHINE", "HKEY_CURRENT_USER": "CURRENT_USER"}[hive] + "\\" + path


GONE = (2, 3, 1018)                          # no such file, no such path, a key marked for deletion
PATIENCE = 5                                 # so many times as long a walk goes on that has seen too little


class Walk:
    """Every place below some, the nearest first or, with a ``seed``, in a random order, so that one the time does not suffice
    for leaves out another part each time. A slow machine is no fault: one that has not seen ``at_least`` so many places when
    its time is up goes on. Nothing is said about ``waiting``, the places whose turn did not come, nor about what lies below
    one in ``shut``: the account may not list it, or nobody can open its name. ``gone``: what was not there."""

    def __init__(self, starts, below, seconds: float, seed: Optional[int] = None, at_least: int = 0) -> None:
        turn = itertools.count().__next__ if seed is None else random.Random(seed).random
        began, waiting, found = time.monotonic(), [(turn(), place) for place in starts], {}
        self.at_least, self.shut, self.gone = at_least, {}, []
        heapq.heapify(waiting)
        while waiting and time.monotonic() - began < (seconds if len(found) >= at_least else PATIENCE * seconds):
            _, place = heapq.heappop(waiting)
            if place in found:
                continue
            found[place] = None
            try:
                for one in below(place):
                    heapq.heappush(waiting, (turn(), one))
            except ValueError as nobodys:
                self.shut[place] = str(nobodys)
            except OSError as refused:
                if refused.winerror in GONE:
                    self.gone.append(place)
                else:
                    self.shut[place] = refused.winerror
        self.found, self.waiting, self.took = list(found), len(waiting), time.monotonic() - began

    def __str__(self) -> str:
        return (f"{len(self.found)} in {self.took:.0f} s, {self.waiting} and all below them not looked at, {len(self.shut)} not to "
                f"be listed ({dict(collections.Counter(self.shut.values()))})")


def as_far_as_they_came(**walks: Walk) -> None:
    """The word of a search that found nothing. Whole: green. Cut off: no proof, a skip that says how far it came. Less than
    its ``at_least``, with all its patience: red, it said nothing."""
    came = "; ".join(f"{name}: {walk}" for name, walk in walks.items())
    short = [name for name, walk in walks.items() if walk.waiting and len(walk.found) < walk.at_least]
    assert not short, f"too little was looked at to say anything about the {' and the '.join(short)}: {came}"
    if any(walk.waiting for walk in walks.values()):
        pytest.skip(f"no hole as far as it came, which is no proof: {came}")


def lets_a_container_in(list_: str, sid: str) -> bool:
    """An access list in Windows' own writing with an entry for this container, or for all of them."""
    return any(who in (sid, "AC", "S-1-15-2-1") for who in re.findall(r"\(A;[^)]*;([^;)]+)\)", list_))
