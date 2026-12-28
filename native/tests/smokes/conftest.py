# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Whose lesson the smokes are (spec C, C5-08): a student's of a school PC, started by the station."""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import sys
import tempfile

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "engine"), str(Path(__file__).resolve().parents[1] / "tools")]
import own_computer  # noqa: E402
from edubotics_station import kit_state, policy, ports, robot_env  # noqa: E402


class Student:
    """``root``: the account's folder, on Windows as long as the station allows (its long paths are off there, and Windows
    judges). ``environment``: a start's own; ``smoke`` has the recorder smoke's two words beside it. ``home`` is where a
    library goes that nobody told where. ``asked``: whom a process of a smoke wanted outside this computer."""

    def __init__(self, made: Path, monkeypatch) -> None:
        self.home, self.temp, self.asked = made / "h", made / "t", own_computer.asked
        name = "Jörg Müller"                                                # umlauts and a space, as on a school's PC
        self.root = made / (name + "r" * (robot_env.ROOT_MAX - len(str(made / name))))
        assert sys.platform != "win32" or len(str(self.root)) == robot_env.ROOT_MAX, f"{made} is too long for this test"
        for folder in (self.home, self.temp):
            folder.mkdir()
        for name in ("HOME", "USERPROFILE", "LOCALAPPDATA", "APPDATA"):
            monkeypatch.setenv(name, str(self.home))
        for name in ("TMPDIR", "TEMP", "TMP"):
            monkeypatch.setenv(name, str(self.temp))
        account = policy.Account(ports.user_sid(), ports.account_name())
        self.place = robot_env.Place(self.root, self.root / "settings.json", kit_state.KitState(made / "k", False, account))
        self.environment = self.place.prepare(1).environment
        self.datasets = Path(self.environment["EDUBOTICS_DATA_ROOT"])
        self.smoke = self.environment | {"EDUBOTICS_SMOKE_RUNTIME": "native", "EDUBOTICS_SMOKE_ROOT": str(self.datasets)}

    def judge(self) -> None:
        """What a lesson may never do, whichever smoke it was: ask the internet, or leave a file outside the folder."""
        assert self.asked == [], "somebody wanted to go out"
        nobodys = [*self.home.rglob("*"), *(self.root / "hf" / "datasets").rglob("*")]
        assert [str(path) for path in nobodys if path.is_file()] == [], "written where the station did not send it"


@pytest.fixture
def student(monkeypatch):
    if sys.platform == "win32":
        import ctypes
        assert ctypes.windll.shell32.IsUserAnAdmin() == 0, "run it as a standard user: an administrator proves nothing"
    made = Path(os.path.realpath(tempfile.mkdtemp(prefix="", dir=os.environ.get("LOCALAPPDATA"))))
    student = Student(made, monkeypatch)
    yield student
    student.place.let_go(1)
    student.judge()
    shutil.rmtree(made)                       # on Windows only once nothing holds a file of it any more
