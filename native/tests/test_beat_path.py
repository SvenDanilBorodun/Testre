# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""``tools/beat_path.py``: on which part of its way a heartbeat was late (spec C, C4-12b)."""

from __future__ import annotations

import collections
import json
from pathlib import Path
import subprocess
import sys
import threading
import time
import types

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import product_path  # noqa: E402,F401
import beat_path  # noqa: E402

pytestmark = pytest.mark.stack
HOLDS = """
import sys, threading, time
sys.path.insert(0, sys.argv[1])
import beat_path
notes = beat_path._Notes(sys.argv[2], "tier")
def holds():
    time.sleep(0.5)
    print(time.monotonic(), flush=True)
    sum(range(10 ** 8))                  # one call into C, and Python's lock with it
threading.Thread(target=holds, name="holds-the-lock").start()
until = time.monotonic() + 4
while time.monotonic() < until:
    notes.did("called")
    time.sleep(0.05)
"""


def _noted(folder: Path, *rows) -> None:
    (folder / "tier-1.jsonl").write_text("".join(json.dumps({"process": "tier", "threads": [], **row}) + "\n" for row in rows), "utf-8")


@pytest.mark.parametrize("late, arose", [(["called", "handed", "sent", "came", "passed"], "no worker of the robot tier came to it"),
                                         (["handed", "sent", "came", "passed"], "the tier's sensor loop had not turned"),
                                         (["came", "passed"], "the arm link did not take it out of the pipe"),
                                         (["passed"], "the arm link did not pass it on"), ([], "between the arm link and the board")])
def test_the_first_hand_that_was_late_is_where_it_arose(tmp_path, late, arose):
    _noted(tmp_path, {"hand": "sent", "since": 1.0, "until": 1.9}, *({"hand": hand, "since": 10.0, "until": 10.8} for hand in late))
    said = beat_path.where(tmp_path, 10.02, 10.81)
    assert arose in said[0] and len(said) == 1 + len(late), said
    assert beat_path.where(tmp_path, 20.0, 20.1) == ["shorter than 0.2 s: nobody noted it"]


def test_who_holds_pythons_lock_is_named(tmp_path):
    ran = subprocess.run([sys.executable, "-c", HOLDS, str(Path(beat_path.__file__).parent), str(tmp_path)], capture_output=True, text=True, timeout=60)
    assert ran.returncode == 0, ran.stderr
    began = float(ran.stdout)
    said = beat_path.where(tmp_path, began, began + 1.0)
    assert "no worker of the robot tier came to it" in said[0], said
    stood = [line for line in said if line.startswith("all of the tier stood still")]
    assert stood, said
    if sys.platform == "darwin":
        assert "nobody can tell here" in stood[0]
    else:
        assert "„holds-the-lock“ had" in stood[0] and "holds" in stood[0].rsplit(" now at ", 1)[1], said


def test_the_hands_are_the_products(tmp_path, monkeypatch):
    """Every one of the five is noted by what the product calls; a name that has moved is red here and not a silent „on time“."""
    from edubotics_armlink import board_client, link
    from edubotics_armlink.client import ArmLinkClient
    from edubotics_robot.arm_bridge.heartbeat import Heartbeat

    for owner, name in ((Heartbeat, "beat"), (ArmLinkClient, "_send_all"), (link.ArmLink, "_on_heartbeat"), (board_client.BoardClient, "_send")):
        monkeypatch.setattr(owner, name, getattr(owner, name))
    hands = []
    monkeypatch.setattr(beat_path, "_Notes", lambda folder, process: types.SimpleNamespace(did=hands.append))
    beat_path._notes_the_tier(str(tmp_path))
    beat_path.in_the_arm_link(str(tmp_path))
    turns = types.SimpleNamespace(_sensor_alive_mono=time.monotonic(), executor=None)
    Heartbeat(types.SimpleNamespace(heartbeat=lambda age: True), lambda: turns, None).beat()
    turns._sensor_alive_mono = time.monotonic() - 5
    Heartbeat(None, lambda: turns, None).beat()
    assert hands == ["called", "handed", "called"], "a sensor loop that stood hands nothing over"
    hands.clear()
    pipe = types.SimpleNamespace(_send_lock=threading.Lock(), _conn=types.SimpleNamespace(send_bytes=lambda body: None), _stats=collections.Counter())
    ArmLinkClient._send_all(pipe, [("sp", b"")])
    ArmLinkClient._send_all(pipe, [("hb", b""), ("sp", b"")])
    link.ArmLink._on_heartbeat(types.SimpleNamespace(_lock=threading.Lock(), _client=None, stats=collections.Counter()), 1)
    written = []
    board = types.SimpleNamespace(_seq=0, _flushed=True, _write_lock=threading.Lock(), _transport=types.SimpleNamespace(write=written.append))
    assert board_client.BoardClient._send(board, "HEARTBEAT", {"session_nonce": 1}) and written
    assert hands == ["sent", "came", "passed"], "each once"


def test_the_tier_is_noted_once(tmp_path, monkeypatch):
    """Its boot is called more than once in a process; noted twice, one standstill reads as two."""
    from edubotics_robot import bootstrap

    booted, noted = [], []
    monkeypatch.setattr(bootstrap, "install", lambda with_shim=True: booted.append(with_shim))
    monkeypatch.setattr(beat_path, "_notes_the_tier", noted.append)
    beat_path.in_the_tier(str(tmp_path))
    bootstrap.install()
    bootstrap.install(with_shim=False)
    assert booted == [True, False] and noted == [str(tmp_path)]
