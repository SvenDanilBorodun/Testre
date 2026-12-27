# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The teleoperation's switch in a whole lesson, until the page has one (C5-02; spec C, C4-12b).

Loaded in the robot tier's own process, before its boot. The leader is real as far as a simulated one goes: its servos are at the end of a line
of their own (``robot_stand``), the arm link reads them, the arm follows, and the recorder records what it always records. Only who asks for the
teleoperation is borrowed: a pupil will press a key on the page, here it is this file, when the lesson says so. With C5-02 it goes."""

from __future__ import annotations

import json
import socket
import threading
import time

import teleop_switch

LOOKS_S = 0.1


def presses(port: int, hub: str) -> None:
    """``port``: the lesson's ``kit_camera.Truth``, which says whether somebody leads. ``hub``: the Hugging Face Hub of this lesson; the station
    hands no such name on, or a school's variable would get the students' tokens."""
    import os

    os.environ["HF_ENDPOINT"], os.environ["HF_HUB_DISABLE_XET"] = hub, "1"
    from edubotics_robot import arm_bridge

    connects = arm_bridge.connect

    def connect(*given):
        bridge = connects(*given)
        threading.Thread(target=_as_told, args=(bridge, port), daemon=True, name="lesson-leader").start()
        return bridge
    arm_bridge.connect = connect


def _as_told(bridge, port: int) -> None:
    asks, on, said = socket.socket(socket.AF_INET, socket.SOCK_DGRAM), False, ""
    asks.settimeout(5.0)
    asks.connect(("127.0.0.1", port))
    while True:
        asks.send(b"0")
        wanted = json.loads(asks.recv(1000))["leads"]
        if wanted != on:
            code = teleop_switch.turn(bridge._link._client, wanted)
            on = wanted if code == "ok" else on
            if code != said:
                print(f"the teleoperation, on: {wanted}: {code}", flush=True)
                said = code
        time.sleep(LOOKS_S)
