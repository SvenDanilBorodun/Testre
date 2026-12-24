# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Which plugged camera is whose, from one look to the next (spec C, C4-10b (a)): no thread, no clock, no Windows.

A camera is what a student can point at; Windows knows it by a link and by when it was plugged in. **The two together are one
plugging-in, and that is proof**: whoever was under them when the student chose is under them still. Every entry of the kit
names both. A link alone proves nothing: a camera without a serial number has it from its socket, so two of one model that
change sockets come back under each other's.

**What is missing proves nothing either**, and never by being equal to another missing thing. A camera Windows gives no time
for, or one from before its start (what was changed while the PC was off, nobody saw), is known only to the process that heard
the choice, for as long as it sees the camera there (``Roles._is_proven``). The station says which cameras were just chosen:
neither the page's list nor the kit is a choice. A camera without VID, PID or name has no model.

A camera whose plugging-in is over is looked for among those of its model (``mf_devices.model``), and one word of the entry
says how much the model proves (``sure``):

* ``ALONE``: no other camera of its model was seen since the student chose it. Then the one that comes is the one that was
  missing, in whatever socket and however its plug bounces; in another socket after ``LINK_REBIND_S``, so that a cable that
  goes back needs no new link. ``COUNTED`` is the same once that has happened: should another one of the model turn up now,
  nobody can say any more which of the two it was.
* ``TWIN``: two of the model are known. A new plugging-in is anybody's then, also in the old socket and at once: the other one
  may have been in the hand.
* ``SERIAL``: two of the model were there at once, with serial numbers of their own. The link is made from the number then, in
  every socket, and is proof by itself.
* ``NOBODY``: nobody can say which camera it is. Nothing is opened for the role until the student chooses again.

**The student's newest choice always wins**: an entry that names a plugging-in that is there is that camera, whatever was
believed before. What was seen is only asked for an entry whose plugging-in is over: a tier that starts again brings the ones
this process knows.

Nobody can see that a camera nobody ever saw beside the missing one of its model is another one: it is taken for it. Nor that
two of a model changed places while the PC slept, should Windows keep their old times.
"""

from __future__ import annotations

import threading
from typing import NamedTuple, Optional

from edubotics_capture import mf_devices

LINK_REBIND_S = 2.0
HERE, ABSENT, LOST, UNSURE = "here", "absent", "lost", "unsure"      # LOST: it was here since the student chose it
ALONE, COUNTED, TWIN, SERIAL, NOBODY = "alone", "counted", "twin", "serial", "nobody"


class Known(NamedTuple):
    """What the kit's entry for ``role`` should say now, in the place of the one that named the plugging-in ``was``."""

    role: str
    was: tuple                   # (path, arrived)
    path: str
    name: str
    arrived: int
    sure: str


class _Camera:
    """The camera of one entry, as far as anybody can say."""

    def __init__(self, entry: dict) -> None:
        self.kind = mf_devices.model(entry["path"], entry["name"])
        self.name, self.at, self.sure = entry["name"], (entry["path"], entry["arrived"]), entry["sure"]
        self.is_here = self.was_here = False
        self.others: frozenset = frozenset()     # what else of its model was plugged in when it was last here
        self.is_told(self.at, self.name, self.sure)

    def is_told(self, at: tuple, name: str, sure: str) -> None:
        """This is what the kit says of it."""
        self.told = (at, name, sure)
        self.last_there = float("-inf")          # when it was last seen under the link the kit has

    def is_at(self, device: mf_devices.Device, others: frozenset, now: float) -> None:
        self.at, self.name, self.others = _plugged_in(device), mf_devices.title(device), others
        self.is_here = self.was_here = True
        if self.at[0] == self.told[0][0]:
            self.last_there = now

    def is_settled(self, now: float) -> bool:
        return self.at[0] == self.told[0][0] or now - self.last_there >= LINK_REBIND_S


def _plugged_in(device: mf_devices.Device) -> tuple:
    return device.link, device.arrived


def _of_its_model(camera: _Camera, devices: Optional[list]) -> list:
    return [device for device in devices or () if mf_devices.model_of(device) == camera.kind]


class Roles:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._cameras: dict = {}                 # role: _Camera
        self._devices: Optional[list] = None     # of the last look
        self._now = float("-inf")
        self._chosen: set = set()                # what this process heard a student choose, while it is there
        # every model of which two were there at once while this process ran: whether serial numbers tell them apart
        self._twins: dict = {}

    # ── what the student chose ─────────────────────────────────────────────

    def choices(self, devices: list) -> list:
        """The plugged cameras as the page offers and the kit keeps them, ``[{path, name, arrived, sure}]``."""
        with self._lock:
            self._count(devices)
            return [{"path": device.link, "name": mf_devices.title(device), "arrived": device.arrived,
                     "sure": {None: ALONE, False: TWIN, True: SERIAL}[self._twins.get(mf_devices.model_of(device))]}
                    for device in devices]

    def assign(self, entries: list, devices: Optional[list], now: float, chosen=()) -> list:
        """The kit's cameras, ``[{role, path, name, arrived, sure}]``, and those of them the student has chosen just now;
        ``devices``: ``None`` for those of the last look."""
        with self._lock:
            self._chosen |= {(camera.at, camera.kind) for camera in map(_Camera, chosen)}
            before, self._cameras = list(self._cameras.values()), {}
            devices = self._devices if devices is None else devices
            for entry in entries:
                camera = _Camera(entry)
                seen = next((one for one in before if one.at == camera.at and one.kind == camera.kind), None)
                if seen is not None and not any(self._is_proven(device, camera) for device in _of_its_model(camera, devices)):
                    seen.is_told(*camera.told)   # no newer choice: what is known of it stays
                    camera = seen
                self._cameras[entry["role"]] = camera
            return self._look(devices, now)

    def _is_proven(self, device: mf_devices.Device, camera: _Camera) -> bool:
        """``device``, of its model, is ``camera``: the same plugging-in, by a time that says so, or since this process has seen it
        there from the student's choice on."""
        return _plugged_in(device) == camera.at and (
            bool(device.arrived) and not device.is_from_before or (camera.at, camera.kind) in self._chosen)

    def look(self, devices: list, now: float) -> list:
        """What a look at the plugged cameras changes: a ``Known`` for each entry of the kit that is not so any more."""
        with self._lock:
            return self._look(devices, now)

    def of(self, role: str) -> tuple:
        """``(state, link)`` as of the last look."""
        state, device = self.camera(role)
        return state, device.link if device else None

    def camera(self, role: str) -> tuple:
        """``(state, Device)``; ``None`` for one that may not be opened."""
        with self._lock:
            camera = self._cameras.get(role)
            if camera is None or camera.sure == NOBODY:
                return UNSURE, None
            if camera.is_here and camera.is_settled(self._now):
                return HERE, next(device for device in self._devices if _plugged_in(device) == camera.at)
            return (LOST if camera.was_here else ABSENT), None

    def doubts(self) -> list:
        """The roles whose camera nobody can say."""
        with self._lock:
            return [role for role, camera in self._cameras.items() if camera.sure == NOBODY]

    # ── a look ─────────────────────────────────────────────────────────────

    def _look(self, devices: Optional[list], now: float) -> list:
        if devices is None:                      # nobody has looked yet
            return []
        self._devices, self._now = devices, now
        self._count(devices)
        self._chosen &= {(_plugged_in(device), mf_devices.model_of(device)) for device in devices}
        cameras = [camera for camera in self._cameras.values() if camera.sure != NOBODY]
        for camera in cameras:                   # those that are where they were, before anybody is looked for
            there = _of_its_model(camera, devices)
            camera.is_here = False
            for device in there:
                if self._is_proven(device, camera):
                    camera.is_at(device, frozenset(_plugged_in(one) for one in there if one is not device), now)
            numbered = self._twins.get(camera.kind)
            has_a_twin = camera.kind in self._twins or sum(one.kind == camera.kind for one in cameras) > 1
            if has_a_twin and camera.sure == COUNTED:
                camera.sure = NOBODY
            elif has_a_twin and camera.sure == ALONE:
                camera.sure = SERIAL if numbered and camera.is_here else TWIN
            elif camera.sure == SERIAL and numbered is False:
                camera.sure = TWIN               # and never back: a third one with the same number may lie in the drawer
        taken = {camera.at for camera in cameras if camera.is_here}
        for camera in cameras:
            if not camera.is_here and camera.sure != NOBODY:
                self._look_for(camera, _of_its_model(camera, devices), taken, now)
        return self._news()

    def _count(self, devices: list) -> None:
        """Two of a model that are there at once show whether their maker gave each its own number: of two with the same one
        Windows gives it to the first, and the other has none."""
        numbers: dict = {}
        for device in devices:
            numbers.setdefault(mf_devices.model_of(device), []).append(device.serial)
        for model, seen in numbers.items():
            if len(seen) > 1:
                self._twins[model] = self._twins.get(model, True) and "" not in seen

    def _look_for(self, camera: _Camera, there: list, taken: set, now: float) -> None:
        """The camera's plugging-in is over: is one of ``there``, all of its model, it?"""
        back = next((device for device in there if device.link == camera.at[0] and _plugged_in(device) not in taken), None)
        found = None
        if camera.sure == TWIN:
            if any(_plugged_in(device) not in taken | camera.others for device in there):
                camera.sure = NOBODY
        elif camera.sure == SERIAL or not all(camera.kind):            # without a model there is only its own link to go by
            found = back
        elif there:                              # one: two would have made it a twin
            found = there[0]
        if found is not None:
            camera.sure = COUNTED if camera.sure == ALONE else camera.sure
            camera.is_at(found, frozenset(_plugged_in(one) for one in there if one is not found), now)

    def _news(self) -> list:
        said = []
        for role, camera in self._cameras.items():
            if camera.sure != NOBODY and camera.is_here and not camera.is_settled(self._now):
                continue                         # it may be put back
            at, name = (camera.at, camera.name) if camera.sure != NOBODY and camera.is_here else camera.told[:2]
            if (at, name, camera.sure) != camera.told:
                said.append(Known(role, camera.told[0], at[0], name, at[1], camera.sure))
                camera.is_told(at, name, camera.sure)
                camera.last_there = self._now if camera.is_here else float("-inf")
        return said
