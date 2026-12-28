# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What the operator's hands have to do before a step of a sitting (spec B, B17): plugs, the switch, the bag, what lies on the table.

``THINGS`` is the one table: a thing, the states it can be in, the word that says „done" and what he does. A step names the states it needs
(``sitting.Step.before``). The page prints these words and the runner asks them, from the same objects; it asks only for what differs
from the step before, one word for each. Where he stands is said with every motion (``announce.STAND``) and asked by the program itself.
What is ``near`` the arm is one thing: a step that needs nothing there says so, or the padded block would still stand in the arm's way.
"""

from __future__ import annotations

from typing import NamedTuple

from . import announce

from edubotics_boardproto import arm_spec_gen as spec

ARM, USB, ESP32 = "the arm", "set-up", "esp32"
# What is printed on the HAT, by the maker's photo (spec B, P49). Both sockets lie at the same edge, each word on its socket's side towards the
# yellow plug: „ESP32-USB“ stands between the two, so the place says it as well.
ESP32_SOCKET = "ESP32 socket (printed ESP32-USB: the outer one, farther from the yellow plug)"
SERVO_SOCKET = "servo socket (printed Bus Servo: the one next to the yellow plug)"


class State(NamedTuple):
    word: str
    does: str


THINGS = {                             # in the order in which it is done
    "usb": {
        "out": State("free", "Every cable off the arm: USB, 12 V, servo cable"),
        "both": State("usb", f"Both USB cables from the computer to the HAT: one into its {ESP32_SOCKET}, one into its {SERVO_SOCKET}"),
        "board": State("usb", f"One USB cable from the computer to the HAT's {ESP32_SOCKET}, and none in its {SERVO_SOCKET}"),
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
        USB: State(USB, "The slide switch SW1 to the set-up position (its end printed USB: the servo bus on the HAT's servo socket)"),
        ESP32: State(ESP32, "The slide switch SW1 to the ESP32 position (its end printed ESP32)"),
    },
    "bed": {
        "scale": State("scale", "The arm alone on the scale"),
        "table": State("table", "The arm on the table, limp, room for your hands all round, a cushion under it"),
        "jig": State("jig", "The arm on its jig, limp"),
        "cushion": State("cushion", f"The arm clamped to the table; under it only the flat cushion where it falls (at most {announce.CUSHION_CM} cm); the camera tower taken "
                                    "off"),
    },
    "bag": {
        0: State("empty", "Nothing hangs on the claw: every bag off"),
        **{grams: State(f"{grams}g", f"The bag of {grams} g taped to the tip of the claw, nothing else on it") for grams in sorted({20, 50, 100, spec.COLLISION_PAYLOAD_G})},
    },
    "near": {
        "nothing": State("clear", f"Nothing else within {announce.FREE_CM} cm of the middle of the arm's base: no padded block, no vise, no sound meter"),
        "block": State("block", "The padded block and its clamp within reach: the program says when it goes where"),
        "gauge": State("gauge", "The force gauge in its vise beside the claw: the program says where it goes"),
        "ear": State("ear", f"The sound meter on its stand, {announce.MICROPHONE_CM} cm from the middle of the arm's base, at its side, where the claw does not come. It is "
                               "not moved until both half hours are over"),
    },
    "film": {
        "ready": State("film", f"The phone on its stand, farther than {announce.FREE_CM} cm: it can film the arm and the cushion at 60 pictures a second"),
    },
    "leader": {
        "sample": State("sample", "ONE loose leader servo alone on the leader's OWN adapter, its OWN 6 V on. NEVER 12 V: it destroys it"),
        "arm": State("leader", "The leader on its OWN adapter, its OWN 6 V supply (NEVER 12 V: it destroys its servos) and its own USB cable"),
    },
}
POWER = {
    "off": State("off", "If the arm still stands, it falls now: first a hand under its forearm. Then 12 V off: the plug out of the HAT, or its switch"),
    "on": State("12v", "12 V on: into the HAT's XT60 plug and nowhere else (its round jack and its screw terminal stay empty)"),
}
PLUGS = ("usb", "servo", "meter")      # moved only while the 12 V is off
LIMP = "Lies the arm limp? Then: "
# A program broke off and the 12 V has to stay on (a trial is open): only board programs run then, and the board lets go by itself.
STANDS = "If the arm still stands: a hand under its forearm, and wait, within 5 minutes it falls limp by itself. "


class Change(NamedTuple):
    thing: str
    state: object
    word: str
    does: str

    def question(self, power="off"):
        """``power``: whether the 12 V is on, None when nobody knows any more."""
        first = "" if self.thing == "power" or power == "off" else LIMP if power == "on" else STANDS + LIMP
        return f"{first}{self.does}. Type {self.word} and Enter when that is so "


def changes(have, want):
    """What has to be done to come from ``have`` ({thing: state}; one that is missing is not known) to ``want``, in its order. When nobody knows
    of the 12 V, the arm may still stand under it: it is switched off first."""
    out, power = [], have.get("power")

    def add(thing, state, words):
        out.append(Change(thing, state, *words))
    different = [thing for thing in THINGS if thing in want and have.get(thing) != want[thing]]
    if power != "off" and (want.get("power") == "off" or any(thing in PLUGS for thing in different) or want.get("power") and power is None):
        add("power", "off", POWER["off"])
        power = "off"
    for thing in different:
        if thing == "near" and "nothing" not in (want[thing], have.get(thing)):       # the vise goes before the sound meter comes
            add(thing, "nothing", THINGS[thing]["nothing"])
        add(thing, want[thing], THINGS[thing][want[thing]])
    if want.get("power") == "on" and power != "on":
        add("power", "on", POWER["on"])
    return out


__all__ = ["ARM", "ESP32", "ESP32_SOCKET", "LIMP", "PLUGS", "POWER", "SERVO_SOCKET", "STANDS", "THINGS", "USB", "Change", "changes"]
