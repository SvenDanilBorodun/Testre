# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Which plugged camera is whose, from one look to the next (spec C, C4-10b (a)): no thread, no clock, no Windows.

The student gave each role a camera, and the kit keeps its link. A camera without a serial number has that link from its
socket: in another one it comes back under another link, and two of one kind that change sockets come back under each
other's. So a link that is there again is not enough, and one rule decides for every kind (``mf_devices.model``): the one
camera that is missing is the one that came. Is more than one missing, or did more than one come, nobody can say which is
which; then every role that lost its camera is ``UNSURE``, nothing is opened for it, and the student assigns it again.

A camera under a new link takes its role after ``LINK_REBIND_S``: whoever puts the cable back where it was needs no new
link. One that stood beside the lost camera is not it, however alike they are. What was seen is kept for as long as the
roles are the same, over the end of a robot tier: only the student's own new choice begins anew.

Nobody can see that two of one kind were swapped while nothing looked, nor that another one of the kind, never seen before,
is the only one there: it is taken for the one that is missing. The V1's two cameras are of two kinds.
"""

from __future__ import annotations

import threading
from typing import NamedTuple, Optional

from edubotics_capture import mf_devices

LINK_REBIND_S = 2.0
HERE, ABSENT, LOST, UNSURE = "here", "absent", "lost", "unsure"      # LOST: it was here since the student chose it


class Moved(NamedTuple):
    """The camera of ``role`` is plugged in elsewhere: the kit gets its new link and name."""

    role: str
    was: str
    path: str
    name: str


class Unsure(NamedTuple):
    """Nobody can say which camera ``role`` has: the kit must not say it either."""

    role: str
    was: str


class Roles:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._chosen: dict = {}                  # role: link, as the student chose them
        self._links: dict = {}                   # role: link now, None once nobody can say
        self._been_here: set = set()             # roles whose camera was there
        self._kinds: dict = {}                   # link: its kind, of every camera seen and every one chosen
        self._last: dict = {}                    # link: Device, of the last look
        self._missing: dict = {}                 # link: since when, of cameras that were there, or are chosen, and are not
        self._came: set = set()                  # links that came while one of their kind was missing

    def assign(self, chosen: list, devices: list, now: float) -> list:
        """The roles of a robot tier that starts, ``[{"role", "path", "name"}]``. The same ones again change nothing."""
        with self._lock:
            links = {one["role"]: one["path"] for one in chosen}
            if links != self._chosen:
                self._chosen, self._links = links, dict(links)
                self._been_here, self._missing, self._came = set(), {}, set()
                self._last = {device.link: device for device in devices}
                self._kinds = {device.link: mf_devices.model_of(device) for device in devices}
                self._kinds.update({one["path"]: mf_devices.model(one["path"], one["name"]) for one in chosen
                                    if one["path"] not in self._last})
                self._missing = {link: now for link in links.values() if link not in self._last}
                self._came = {link for link in self._last if link not in links.values()}
            return self._look(devices, now)

    def look(self, devices: list, now: float) -> list:
        """What a look at the plugged cameras changes: ``Moved`` and ``Unsure``."""
        with self._lock:
            return self._look(devices, now)

    def of(self, role: str) -> tuple:
        """``(state, link)`` as of the last look."""
        with self._lock:
            link = self._links.get(role)
            if link is None:
                return UNSURE, None
            if link in self._last:
                return HERE, link
            return (LOST if role in self._been_here else ABSENT), link

    def _look(self, devices: list, now: float) -> list:
        there = {device.link: device for device in devices}
        for link, device in self._last.items():
            if link not in there or there[link].arrived != device.arrived:
                self._missing.setdefault(link, now)
                self._came.discard(link)
        for link, device in there.items():
            self._kinds[link] = mf_devices.model_of(device)
            if link not in self._last or self._last[link].arrived != device.arrived:
                self._came.add(link)
        self._last = there
        said = [one for kind in {self._kinds[link] for link in self._missing} for one in self._settle(kind, now)]
        self._came = {link for link in self._came if any(self._kinds[link] == self._kinds[lost] for lost in self._missing)}
        self._been_here |= {role for role, link in self._links.items() if link in there}
        return said

    def _settle(self, kind, now: float) -> list:
        """One kind: who of it is missing, and who of it came."""
        missing = [link for link in self._missing if self._kinds[link] == kind]
        came = [link for link in self._came if self._kinds[link] == kind]
        whose = {link: role for role, link in self._links.items() if link in missing}
        if not came:
            return []
        if len(missing) == len(came) == 1:
            (lost,), (found,) = missing, came
            role: Optional[str] = whose.get(lost)
            if found != lost and role is not None:
                if now - self._missing[lost] < LINK_REBIND_S:
                    return []
                self._links[role] = found
            del self._missing[lost]
            self._came.discard(found)
            return [Moved(role, lost, found, mf_devices.title(self._last[found]))] if self._links.get(role) == found != lost else []
        for link in came:                        # they are known from here on, each under the link it has
            self._missing.pop(link, None)
            self._came.discard(link)
        for role in whose.values():
            self._links[role] = None
        return [Unsure(role, link) for link, role in whose.items()]
