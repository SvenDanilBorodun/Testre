# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What the operator's hands have to do before a step of a sitting (spec B, B17): plugs, the switch, the bag, what lies on the table.

``THINGS`` is the one table: a thing, the states it can be in, the word that says „done" and what he does. A step names the states it needs
(``sitting.Step.before``). The page prints these words and the runner asks them, from the same objects; it asks only for what differs
from the step before, one word for each. Where he stands is said with every motion (``announce.STAND``) and asked by the program itself.
"""

from __future__ import annotations

from typing import NamedTuple

from . import announce

ARM, USB, ESP32 = "the arm", "set-up", "esp32"


class State(NamedTuple):
    word: str
    does: str


THINGS = {                             # in the order in which it is done
    "usb": {
        "out": State("free", "Every cable off the arm: USB, 12 V, servo cable"),
        "both": State("usb", "Both USB cables from the computer to the HAT: one into its ESP32 socket, one into its servo socket"),
        "board": State("usb", "One USB cable from the computer to the HAT's ESP32 socket"),
    },
    "servo": {
        ARM: State("arm", "THE ARM'S SERVO CABLE into the HAT's servo plug, no loose servo with it"),
        "STS3215": State("3215", "The arm's servo cable out of the HAT. ONLY the loose STS3215 in, lying free, nothing on its horn"),
        "STS3250": State("3250", "The arm's servo cable out of the HAT. ONLY the loose STS3250 in, lying free, nothing on its horn"),
    },
    "meter": {
        "in": State("meter", "The meter into the 12 V line, where you can read its amperes; the infrared thermometer beside you"),
    },
    "sw1": {
        USB: State(USB, "The slide switch SW1 to the set-up position (the servo bus on the HAT's servo socket)"),
        ESP32: State(ESP32, "The slide switch SW1 to the ESP32 position"),
    },
    "bed": {
        "scale": State("scale", "The arm alone on the scale"),
        "table": State("table", "The arm on the table, limp, room for your hands all round, a cushion under it"),
        "jig": State("jig", "The arm on its jig, limp"),
        "cushion": State("cushion", f"The arm clamped to the table; under it only the flat cushion where it falls (at most {announce.CUSHION_CM} cm); the camera tower taken "
                                    f"off; {announce.FREE_CM} cm free all round"),
    },
    "bag": {
        0: State("empty", "Nothing hangs on the claw: every bag off"),
        **{grams: State(f"{grams}g", f"The bag of {grams} g taped to the tip of the claw, nothing else on it") for grams in (20, 50, 100)},
    },
    "block": {
        "ready": State("block", "The padded block and its clamp within reach: the program says when it goes where"),
    },
    "gauge": {
        "ready": State("gauge", "The force gauge in its vise beside the claw: the program says where it goes"),
    },
    "ear": {
        "stands": State("ear", f"The sound meter on its stand, {announce.MICROPHONE_CM} cm from the middle of the arm's base, at its side, where the claw does not come. It is "
                               "not moved until both half hours are over"),
    },
    "film": {
        "ready": State("film", "The phone on its stand: it can film the arm and the cushion at 60 pictures a second"),
    },
    "leader": {
        "sample": State("sample", "ONE loose leader servo alone on the leader's OWN adapter, its OWN 6 V on. NEVER 12 V: it destroys it"),
        "arm": State("leader", "The leader on its OWN adapter, its OWN 6 V supply (NEVER 12 V: it destroys its servos) and its own USB cable"),
    },
}
POWER = {
    "off": State("off", "12 V off: the plug out of the HAT, or its switch"),
    "on": State("12v", "12 V on: into the HAT's XT60 plug and nowhere else (its round jack and its screw terminal stay empty)"),
}
PLUGS = ("usb", "servo", "meter")      # moved only while the 12 V is off
LIMP = "Lies the arm limp? Then: "


class Change(NamedTuple):
    thing: str
    state: object
    word: str
    does: str

    def question(self, limp=False):
        return f"{LIMP if limp else ''}{self.does}. Type {self.word} and Enter when that is so "


def changes(have, want):
    """What has to be done to come from ``have`` ({thing: state}; one that is missing is not known) to ``want``, in its order."""
    out, power = [], have.get("power")

    def add(thing, state, words):
        out.append(Change(thing, state, *words))
    different = [thing for thing in THINGS if thing in want and have.get(thing) != want[thing]]
    if (want.get("power") == "off" or any(thing in PLUGS for thing in different)) and power != "off":
        add("power", "off", POWER["off"])
        power = "off"
    for thing in different:
        add(thing, want[thing], THINGS[thing][want[thing]])
    if want.get("power") == "on" and power != "on":
        add("power", "on", POWER["on"])
    return out


__all__ = ["ARM", "ESP32", "LIMP", "PLUGS", "POWER", "THINGS", "USB", "Change", "changes"]
