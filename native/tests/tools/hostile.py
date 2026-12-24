# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What another account, an editor or a broken disk can leave in a file of the station (spec C, C4-08a; Appendix 4 B6).

``kit_file`` makes a whole ``kit.json`` and says what has to be read out of it, without asking the code under test: a good
slot is one the product's own writer wrote a moment ago (``Written``), a bad one is such a kit with ONE thing wrong
(``DEFECTS``) and a right sum over it, or no slot at all. ``junk`` makes any JSON whatever, for the readers of the other
files."""

from __future__ import annotations

import hashlib
import json
import random

TEXTS = ["", " ", "x", "cam-a", "scene", "gripper", "tower_v1", "legacy", "\ud800", "cam-\udcff", "\U0001f600", "\0", "a\nb", "\r",
         "\u2028", "\u202e", "\u00a0", "\x7f", "\x9b", "ä" * 900, "\U0001f600" * 800, "x" * 20_000, "%USERSID%", "..", "C:\\", "\\\\s\\x"]
NUMBERS = [0, 1, -1, 7.0, 0.5, 1e308, float("inf"), float("nan"), 2 ** 31, 2 ** 32, 2 ** 62 - 1, 2 ** 62, 10 ** 30, 10 ** 4299]


def junk(dice: random.Random, depth: int = 0):
    """Any JSON value; the names of the station's own keys are among those of an object."""
    kind = dice.randrange(11)
    if kind < 4:
        return dice.choice(TEXTS)
    if kind == 4:
        return dice.choice(NUMBERS)
    if kind == 5:
        return dice.choice([True, False, None])
    if depth > 3:
        return None
    if kind < 8:
        return [junk(dice, depth + 1) for _ in range(dice.randrange(4))]
    keys = [*TEXTS, "path", "name", "role", "port", "arm_trim", "schema", "camera_roles", "station_id", "sid"]
    return {dice.choice(keys): junk(dice, depth + 1) for _ in range(dice.randrange(5))}


def deep(levels: int = 3_000) -> str:
    return "[" * levels + "]" * levels


def forged(number, text, size: int) -> bytes:
    """A slot of ``size`` bytes with a right sum over ``<number> <text>``."""
    line = f"{number} ".encode() + (text if isinstance(text, bytes) else text.encode("utf-8", "surrogatepass"))
    return (hashlib.sha256(line).hexdigest().encode() + b" " + line + b"\n")[:size].ljust(size)


def entry(path: str, role: str, name: str = "", arrived: int = 11, sure: str = "alone") -> dict:
    """A camera as ``kit.json`` has it, its keys in the writer's order."""
    return {"path": path, "name": name, "arrived": arrived, "sure": sure, "role": role}


def _in(change):
    """A defect of the content: ``change(content, dice)`` alters the object before it is written."""
    def made(number, content, dice):
        content = json.loads(json.dumps(content))
        changed = change(content, dice)
        return number, json.dumps(content if changed is None else changed)
    return made


def _of_a_camera(**values):
    def change(content, dice):
        content["camera_roles"] = [entry("cam-a", "scene", "Turm") | values]
    return _in(change)


def _set(**values):
    return _in(lambda content, dice: content.update(values))


def _number(number):
    return lambda _, content, dice: (number, json.dumps(content))


def _written(write):
    return lambda number, content, dice: (number, write(content))


# One thing wrong with a kit that is right otherwise; every one has a right sum, so only the content tells.
DEFECTS = {
    **{f"the number {str(number)[:24]!r}": _number(number) for number in (
        -1, 2 ** 32, 2 ** 62 - 2, 2 ** 62 - 1, 2 ** 62, 10 ** 30, 10 ** 4299, "01", "1_0", "+1", "1.0", "", "x", "\u0661")},
    "a lone surrogate in a name": _of_a_camera(name="Kamera \ud800"),
    "a lone surrogate in a path": _of_a_camera(path="cam-\udcff"),
    "a name of two lines": _of_a_camera(name="Turm\n[FEHLER] x"),
    "a name that turns the line round": _of_a_camera(name="\u202eTurm"),
    "a name with a blank behind it": _of_a_camera(name="Turm "),
    "a name too long": _of_a_camera(name="n" * 5_000),
    "a path too long": _of_a_camera(path="p" * 5_000),
    "no path": _of_a_camera(path=""),
    "a name that is none": _of_a_camera(name=7),
    "a path that is none": _of_a_camera(path=["cam-a"]),
    "an unknown role": _of_a_camera(role="driver"),
    "a role that is none": _of_a_camera(role={"scene": 1}),
    "one more word about a camera": _of_a_camera(more=1),
    "a camera that is none": _set(camera_roles=[1]),
    "a camera without a name": _set(camera_roles=[{"path": "cam-a", "arrived": 11, "sure": "alone", "role": "scene"}]),
    "a camera of before, that nobody asked when it came": _set(camera_roles=[{"path": "cam-a", "name": "", "role": "scene"}]),
    "a time that is none": _of_a_camera(arrived="11"),
    "a time by word": _of_a_camera(arrived=True),
    "a time before all time": _of_a_camera(arrived=-1),
    "a time nobody can write": _of_a_camera(arrived=2 ** 64),
    "a certainty nobody knows": _of_a_camera(sure="surely"),
    "a certainty that is none": _of_a_camera(sure=["alone"]),
    "two scenes": _set(camera_roles=[entry(path, "scene") for path in ("cam-a", "cam-b")]),
    "one camera twice": _set(camera_roles=[entry("cam-a", role) for role in ("scene", "gripper")]),
    "cameras that are none": _set(camera_roles={"a": 1}),
    "a profile in capitals": _set(scene_camera_profile="Tower_V1"),
    "a profile nobody knows": _set(scene_camera_profile="tower_v2"),
    "a profile that is none": _set(scene_camera_profile=None),
    "a wrist camera by number": _set(wrist_camera=1),
    "a wrist camera by word": _set(wrist_camera="true"),
    "an id too short": _set(station_id="x"),
    "an id with a letter it cannot have": _set(station_id="ä" * 20),
    "no id": _set(station_id=None),
    "an empty id": _set(station_id=""),
    "one more key": _set(later={"a": 1}),
    "one more key that cannot be printed": _set(**{"\ud800": 1}),
    "another schema": _set(schema=2),
    "a schema by word": _set(schema="1"),
    "a key gone": _in(lambda content, dice: content.pop(dice.choice(list(content))) and None),
    "the keys in another order": _in(lambda content, dice: dict(reversed(content.items()))),
    "a list": _in(lambda content, dice: [content]),
    "nothing": _in(lambda content, dice: {}),
    "not a number": _set(later=float("nan")),
    "one key twice": _written(lambda content: json.dumps(content)[:-1] + ', "wrist_camera": true}'),
    "one key twice, the same": _written(lambda content: '{"schema": 1, ' + json.dumps(content)[1:]),
    "no blanks": _written(lambda content: json.dumps(content, separators=(",", ":"))),
    "an editor's lines": _written(lambda content: json.dumps(content, indent=1).replace("\n", "\r\n")),
    "one more blank": _written(lambda content: json.dumps(content) + " "),
    "a mark in front": _written(lambda content: b"\xef\xbb\xbf" + json.dumps(content).encode()),
    "two bytes a letter": _written(lambda content: json.dumps(content).encode("utf-16")),
    "letters as they are": _written(lambda content: json.dumps(
        {**content, "camera_roles": [entry("cam-a", "scene", "Kamera für Szene")]}, ensure_ascii=False)),
    "a wall of cameras in four bytes a letter": _written(lambda content: json.dumps({**content, "camera_roles": [
        entry("\U0001f600" * 800, role, "\U0001f600" * 200) for role in ("scene", "gripper")]}, ensure_ascii=False)),
    "deeper than anybody reads": _written(lambda content: '{"schema": 1, "later": ' + deep() + "}"),
}


class Written:
    """What the product's own writer writes: every slot it ever filled, in its order. ``change(kit)`` writes the kit that is
    asked for and returns the whole file's bytes."""

    def __init__(self, change, size: int, kits: list) -> None:
        self.slots: list = []                    # (which one, its bytes, the kit)
        before = b" " * 2 * size
        for kit in kits:
            raw = change(kit).ljust(2 * size)
            (at,) = [at for at in (0, 1) if raw[at * size:(at + 1) * size] != before[at * size:(at + 1) * size]]
            self.slots.append((at, raw[at * size:(at + 1) * size], kit))
            before = raw


def no_slot(dice: random.Random, good: bytes) -> bytes:
    """Bytes that are no slot: a write that was cut off, a sector of something else, an editor's file, nothing."""
    size = len(good)
    end = len(good.rstrip())
    kind = dice.randrange(8)
    if kind == 0:
        return b" " * size
    if kind == 1:
        return b"\0" * size
    if kind == 2:
        return dice.randbytes(size)
    if kind == 3:                                # cut off, over whatever was there
        cut = dice.randrange(end)
        return good[:cut] + (b"\0" if good[cut:cut + 1] != b"\0" else b"\1") + dice.choice([b" ", b"\0", b"x"]) * (size - cut - 1)
    if kind == 4:                                # one bit
        at = dice.randrange(end)
        return good[:at] + bytes([good[at] ^ 1 << dice.randrange(8)]) + good[at + 1:]
    if kind == 5:                                # one byte behind it, where nothing counts but the form
        at = dice.randrange(end + 1, size)
        return good[:at] + dice.choice([b"\0", b"\n", b"x", b"\t"]) + good[at + 1:]
    if kind == 6:                                # plain JSON, as a hand or an editor leaves it
        return json.dumps(junk(dice)).encode()[:size].ljust(size)
    return json.dumps({"schema": 1, "station_id": "a" * 20, "wrist_camera": True}).encode().ljust(size)


def bad_slot(dice: random.Random, slot: tuple, size: int) -> tuple:
    """``(what is wrong, the bytes)`` out of a good slot's ``(which one, its bytes, the kit)``."""
    _, good, _ = slot
    if dice.random() < 0.35:
        return "no slot", no_slot(dice, good)
    name = dice.choice(list(DEFECTS))
    _, number, text = good.split(b" ", 2)
    return name, forged(*DEFECTS[name](number.decode(), json.loads(text), dice), size)


def kit_file(dice: random.Random, written: Written, size: int) -> tuple:
    """``(what lies there, the file's bytes, the kit that counts or None)``. Two good slots are two that follow each other, as
    every write leaves them."""
    at = dice.randrange(1, len(written.slots))
    two = {slot[0]: slot for slot in written.slots[at - 1:at + 1]}
    which = dice.choice(["both", 0, 1, None])
    if which == "both":
        return "both", two[0][1] + two[1][1], written.slots[at][2]
    parts = {number: bad_slot(dice, two[number], size) for number in (0, 1) if number != which}
    raw = b"".join(two[number][1] if number == which else parts[number][1] for number in (0, 1))
    return str({number: part[0] for number, part in parts.items()}), raw, None if which is None else two[which][2]
