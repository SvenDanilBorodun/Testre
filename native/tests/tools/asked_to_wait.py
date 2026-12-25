# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What a thread asks to wait for, beside how long something took.

A clock cannot tell a product that waits from a computer that is busy. What was asked for can: a sleep of 6 s is one of 6 s on
any machine, and a busy one asks for nothing. So a bar on time that a loaded machine may miss once is held to the clock's fastest
try, and to this in every try: a path that waits now and then has no fast try to hide behind.

Seen are ``time.sleep``, every wait on a condition (an event, a queue, a future, a barrier) and the wait for a thread or a process
to end. A lock that somebody else holds is not: that is the clock's."""

from __future__ import annotations

from multiprocessing.process import BaseProcess
import os
import threading
import time
from typing import NamedTuple, Optional


def tries(on_a_workstation: int) -> int:
    """How often the clock may be asked. GitHub's machines meet these bars at once, and a second try there would hide what is slow
    now and then. Both legs of the proof set this name; ``GITHUB_ACTIONS`` does not reach the Windows one's account."""
    return 1 if os.environ.get("EDUBOTICS_NATIVE_STACK") == "1" else on_a_workstation


class Wait(NamedTuple):
    what: str
    seconds: Optional[float]     # as asked for; ``None``: for ever
    came: bool                   # what it waited for; never for a sleep


class AskedToWait:
    """``waits`` of one thread, the one that enters it unless another is named, for as long as it is on."""

    def __init__(self, thread: Optional[threading.Thread] = None) -> None:
        self.waits: list = []
        self._thread = thread
        self._real: list = []

    def in_vain_s(self) -> float:
        """What it asked for and got nothing by: every sleep, and each wait that ran out."""
        return sum(wait.seconds for wait in self.waits if not wait.came)

    def __enter__(self) -> "AskedToWait":
        self._thread = self._thread or threading.current_thread()
        sleep, wait = time.sleep, threading.Condition.wait

        def asks_to_sleep(seconds) -> None:
            self._note("sleep", seconds, False)
            sleep(seconds)

        def asks_for_a_condition(condition, timeout=None) -> bool:
            came = wait(condition, timeout)
            self._note("condition", timeout, came)
            return came
        self._put(time, "sleep", asks_to_sleep)
        self._put(threading.Condition, "wait", asks_for_a_condition)
        for kind in (threading.Thread, BaseProcess):
            self._put(kind, "join", self._asks_for_the_end(kind.join))
        return self

    def __exit__(self, *exc) -> None:
        for place, name, real in reversed(self._real):
            setattr(place, name, real)

    def _asks_for_the_end(self, join):
        def asks(one, timeout=None) -> None:
            join(one, timeout)
            self._note(f"the end of {one.name}", timeout, not one.is_alive())
        return asks

    def _put(self, place, name: str, instead) -> None:
        self._real.append((place, name, getattr(place, name)))
        setattr(place, name, instead)

    def _note(self, what: str, seconds: Optional[float], came: bool) -> None:
        if threading.current_thread() is self._thread:
            self.waits.append(Wait(what, seconds, came))
