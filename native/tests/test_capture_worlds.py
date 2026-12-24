# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Whole worlds against the rules of ``edubotics_capture.roles``: the oracle of who a camera is.

Written from what the rules promise and not from how they do it; after the walks of the package's independent checker, whose
first ones found what the builder's own never asked. A ``Glass`` is a camera with a paint mark on it: only the world knows
which one is under a link. The world has sockets, a clock somebody sets, a Windows that starts anew or only wakes up (its
ordinary „Herunterfahren“ is that too), that renews the times of arrival over a sleep or keeps them, or gives none at all;
makers that write one serial number into a whole model, or into two models; and a second account whose app looks at the same
cameras and writes the same kit.

Held after every single step:

* **A choice is obeyed at once**, whatever it names.
* **A role is never on another glass than the one its student chose last**, but for two cases nobody can see, and which are
  counted: ``unseen``, another one of the model that no app saw beside the chosen one since; and ``slept``, two that
  changed places while the PC slept, when Windows kept their old times. Both need two of one model.
* **A camera that is the only one of its model is never in doubt**, and is back within four quiet seconds of looking.
"""

from __future__ import annotations

import collections
from pathlib import Path
import random
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import fake_pc  # noqa: E402,F401  (puts native/capture and native/engine on the path)
from edubotics_capture import mf_devices, roles  # noqa: E402
from edubotics_station import kit_state  # noqa: E402

pytestmark = pytest.mark.depsfree
SECOND = 10_000_000              # of Windows' times
QUIET_S = 4.0


class Glass:
    """``name``: ``model`` and a letter. ``socket`` is None while it lies on the desk."""

    def __init__(self, model: int, letter: str, kind: tuple, serial: str) -> None:
        self.name, self.kind, self.serial = f"{model}{letter}", kind, serial
        self.socket = self.last_socket = None
        self.arrived = 0
        self.has_the_number = False              # Windows gives a serial number to the first camera that brings it
        self.beside: set = set()                 # glass of its model that an app has seen plugged in together with it


class World:
    def __init__(self, dice: random.Random, models: int, twins: int, one_serial: bool, keeps_times: bool, gives_times: bool) -> None:
        self.dice, self.keeps_times, self.gives_times = dice, keeps_times, gives_times
        self.now, self.clock_is_ahead = 0.0, 1_000_000.0
        self.glass: list = []
        for model in range(models):
            kind = ("1111", "2220" if one_serial else str(2220 + model), f"Kamera {model}")
            for letter in "abc"[:twins if model == 0 or dice.random() < 0.3 else 1]:
                serial = "SN0001" if one_serial else dice.choice(("", "", f"S{model}{letter}", "SN0001"))
                self.glass.append(Glass(model, letter, kind, serial))
        self.windows_began = self.clock()
        for glass in self.glass:
            self.plug(glass, self.free_socket())

    def clock(self) -> int:
        return int((self.now + self.clock_is_ahead) * SECOND)

    def there(self) -> list:
        return [glass for glass in self.glass if glass.socket]

    def free_socket(self) -> int:
        return self.dice.choice([socket for socket in range(1, 9) if socket not in [glass.socket for glass in self.glass]])

    def plug(self, glass: Glass, socket: int) -> None:
        glass.socket, glass.arrived = socket, self.clock()
        glass.has_the_number = bool(glass.serial) and not any(
            other.has_the_number and (other.kind[:2], other.serial) == (glass.kind[:2], glass.serial)
            for other in self.there() if other is not glass)

    def pull(self, glass: Glass) -> None:
        glass.last_socket, glass.socket, glass.has_the_number = glass.socket, None, False

    def link(self, glass: Glass) -> str:
        own = glass.serial if glass.has_the_number else f"7&2a5f0b2&0&{glass.socket:04}"
        return rf"\\?\usb#vid_{glass.kind[0]}&pid_{glass.kind[1]}&mi_00#{own}#{{e5}}\global"

    def under(self, link: str):
        return next((glass for glass in self.there() if self.link(glass) == link), None)

    def devices(self) -> list:
        """As ``mf_devices.plugged`` gives them to an app that looks."""
        for glass in self.there():
            glass.beside |= {other for other in self.there() if other is not glass and other.kind == glass.kind}
        return [mf_devices.Device(self.link(glass), glass.kind[2], glass.arrived if self.gives_times else 0,
                                  f"Port_#{glass.socket:04}.Hub_#0001", glass.serial if glass.has_the_number else "",
                                  self.gives_times and glass.arrived < self.windows_began - 60 * SECOND) for glass in self.there()]

    def night(self, windows_starts: bool) -> set:
        """An hour without the app looking; sometimes two cameras change places. The glass that did while the PC only slept and
        Windows kept the times: what nobody can see. After a real start the old times say so themselves."""
        before = {glass.socket: (glass, glass.arrived, glass.has_the_number) for glass in self.there()}
        moved = set()
        if len(before) > 1 and self.dice.random() < 0.5:
            one, two = self.dice.sample(self.there(), 2)
            one.socket, two.socket = two.socket, one.socket
            moved = {one, two}
        self.now += 3600.0
        if windows_starts:
            self.windows_began = self.clock()
        kept = set()
        for glass in self.there():
            was, arrived, had_the_number = before[glass.socket]
            looks_the_same = was is glass or was.kind == glass.kind and not had_the_number and not glass.serial
            if (self.keeps_times or not self.gives_times) and looks_the_same:
                glass.arrived, glass.has_the_number = arrived, had_the_number
                kept.add(glass)
            else:
                glass.has_the_number = False
                self.plug(glass, glass.socket)
        return moved & kept if not windows_starts else set()


def live(seed: int, steps: int = 220, models: int = 2, twins: int = 1, one_serial: bool = False, keeps_times: bool = False,
         gives_times: bool = True, clock_is_set: bool = False, nights: bool = False, accounts: int = 1) -> collections.Counter:
    """One world's life. Raises at the first broken rule, with the last things that happened."""
    dice = random.Random(seed)
    world = World(dice, models, twins, one_serial, keeps_times, gives_times)
    has_twins = {kind for kind, count in collections.Counter(glass.kind for glass in world.glass).items() if count > 1}
    apps = [roles.Roles() for _ in range(accounts)]
    kit, chosen, slept = [], {}, set()
    quiet, met, story = 0.0, collections.Counter(), collections.deque(maxlen=9)

    def hear(news: list) -> None:
        nonlocal kit
        for known in news:
            story.append((round(world.now, 1), known.role, known.sure))
            kit = kit_state.with_camera(kit, known.role, known.was,
                                        kit_state.camera_of(known.path, known.name, known.arrived, known.sure))

    def tell(app: int, chosen=()) -> None:
        hear(apps[app].assign([dict(entry) for entry in kit], None, world.now, chosen))

    def look(app: int) -> None:
        hear(apps[app].look(world.devices(), world.now))

    def begin(app: int) -> None:
        """A process begins: the kit first, or a look, or a page that lists the cameras for a student who chooses nothing."""
        order = dice.randrange(3)
        if order:
            look(app)
        if order == 2:
            apps[app].choices(world.devices())
        tell(app)

    def judge() -> None:
        for role, glass in list(chosen.items()):
            state, link = apps[0].of(role)
            if state == roles.HERE and (there := world.under(link)) is not None and there is not glass:
                why = "slept" if slept & {there, glass} else "unseen" if there not in glass.beside else None
                assert why, (seed, role, "is on", there.name, "and not on", glass.name, *story)
                met[why] += 1
                del chosen[role]
            elif state == roles.UNSURE:
                assert glass.kind in has_twins, (seed, role, glass.name, "is the only one of its model and in doubt", *story)
                met["asked for"] += 1
                del chosen[role]
            elif state != roles.HERE and glass.socket and glass.kind not in has_twins:
                assert quiet < QUIET_S, (seed, role, glass.name, state, "after", quiet, "quiet seconds", *story)

    def choose() -> None:
        nonlocal kit
        look(0)
        offered = {choice["path"]: choice for choice in apps[0].choices(world.devices())}
        picked = dice.sample(world.there(), min(len(world.there()), dice.choice((1, 2))))
        chosen.clear(), slept.clear()
        chosen.update(zip(("scene", "gripper"), picked))
        for glass in world.glass:
            glass.beside = set()
        world.devices()
        kit = [{**offered[world.link(glass)], "role": role} for role, glass in chosen.items()]
        story.append((round(world.now, 1), "chosen", {role: glass.name for role, glass in chosen.items()}))
        tell(0, kit)
        met["choices"] += 1
        for role, glass in chosen.items():
            assert apps[0].of(role) == (roles.HERE, world.link(glass)), (seed, role, glass.name, "was not obeyed", *story)

    for _ in range(steps):
        passed = dice.choice((0.2, 0.3, 0.7, 1.0, 1.0, 2.5))
        world.now, quiet = world.now + passed, quiet + passed
        what, on_the_desk = dice.random(), [glass for glass in world.glass if not glass.socket]
        if what < 0.22 and world.there():
            glass = dice.choice(world.there())
            world.pull(glass)
            story.append((round(world.now, 1), "pulled", glass.name))
            quiet = 0.0
        elif what < 0.50 and on_the_desk:
            glass, taken = dice.choice(on_the_desk), [other.socket for other in world.glass]
            sockets = [world.free_socket(), *(old for old in {other.last_socket for other in on_the_desk} if old and old not in taken)]
            world.plug(glass, dice.choice(sockets))
            story.append((round(world.now, 1), "plugged", glass.name, glass.socket))
            quiet = 0.0
        elif what < 0.56:
            apps[0] = roles.Roles()
            story.append((round(world.now, 1), "a new process"))
            begin(0)
        elif what < 0.60:
            tell(0)
        elif what < 0.62:
            apps[0].choices(world.devices())     # the page lists them, and nobody chooses
        elif what < 0.66 and clock_is_set:
            world.clock_is_ahead += dice.choice((-7200, -90, -5, 5, 90, 7200, 10 ** 7))
        elif what < 0.70 and nights:
            windows_starts = dice.random() < 0.5
            slept |= world.night(windows_starts)
            story.append((round(world.now, 1), "Windows started" if windows_starts else "slept"))
            quiet = 0.0
            if windows_starts:
                apps = [roles.Roles() for _ in range(accounts)]
                begin(0)
        elif what < 0.78 and world.there():
            choose()
        if gives_times and dice.random() < 0.25:
            quiet = 0.0                          # a hand is quicker than a look a second; the promise is an app's that looks
            continue
        for other in range(1, accounts):         # it looks at its own moments, and hears of the kit when it does
            if dice.random() < 0.1:
                tell(other)
            look(other)
            if dice.random() < 0.1:
                tell(0)
        look(0)
        judge()
    return met


# The V1's kit has two models, one of each.
V1 = {
    "at a desk": {}, "whose clock is set": {"clock_is_set": True, "nights": True},
    "whose times outlive the night": {"keeps_times": True, "clock_is_set": True, "nights": True},
    "that gives no times": {"gives_times": False, "nights": True},
    "with one serial number in both models": {"one_serial": True, "keeps_times": True, "clock_is_set": True, "nights": True},
    "with one serial number and no times": {"one_serial": True, "gives_times": False, "nights": True},
    "with two accounts": {"accounts": 2, "nights": True}}
TWINS = {
    "at a desk": {}, "three of them": {"models": 1, "twins": 3}, "whose clock is set": {"clock_is_set": True, "nights": True},
    "whose times outlive the night": {"keeps_times": True, "nights": True},
    "that gives no times": {"gives_times": False, "nights": True},
    "with two accounts": {"accounts": 2}}
WORLDS = 60                      # of each kind; about 20 ms a world


@pytest.mark.parametrize("pc", V1)
def test_the_v1_s_two_cameras_are_never_mistaken_and_never_in_doubt(pc):
    met = sum((live(seed, **V1[pc]) for seed in range(WORLDS)), collections.Counter())
    assert met["choices"] > 10 * WORLDS and set(met) == {"choices"}, met


@pytest.mark.parametrize("pc", TWINS)
def test_two_of_one_model_are_asked_for_and_never_mistaken(pc):
    """``unseen`` and ``slept`` are said where the roles are given; the first is what brings a single camera back by itself."""
    met = sum((live(seed, **{"twins": 2, **TWINS[pc]}) for seed in range(WORLDS)), collections.Counter())
    assert met["choices"] > 10 * WORLDS and met["asked for"] > WORLDS, met
    assert not met["slept"] or TWINS[pc].get("keeps_times") or not TWINS[pc].get("gives_times", True), met
