# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The broker of the students' programs beside the robot tier (spec C, C6-03, C4-08a): it lives and ends with the tier, its
last word is what ``/status.sandbox`` says, and nothing of it disturbs Blockly."""

from __future__ import annotations

import contextlib
from pathlib import Path
import re
import sys
import threading
import time

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import station_rig  # noqa: E402

from edubotics_station import supervisor  # noqa: E402

pytestmark = pytest.mark.stack
NOT_CLEAN, JAVA_OFF = "Vom letzten Programm liegt noch etwas da.", "Java-Programme starten auf diesem PC nicht."
SERVES_BOTH = {"event": "ready", "message": ""}


@contextlib.contextmanager
def _rig(folder):
    """In the test and no fixture: pytest changes ``sys.stderr`` between the two, and with it the station's log would go."""
    with station_rig.Rig(folder) as rig:
        yield rig
        assert not re.search("could not be started|failed on an event", _station_log(rig))


def _station_log(rig) -> str:
    """The whole of it: the page's lines (``Rig.log``) are the marked ones alone."""
    rig.log()                                # its last lines are written by now
    return (rig.logs / "station.log").read_text("utf-8")


def _until(found, seconds: float = 30.0) -> None:
    end = time.monotonic() + seconds
    while not found():
        assert time.monotonic() < end
        time.sleep(0.01)


def test_the_broker_lives_and_ends_with_the_tier(tmp_path):
    with _rig(tmp_path) as rig:
        said = {"event": "ready", "message": JAVA_OFF}
        rig.stage.order(sandbox={"says": said})
        rig.up()
        _until(lambda: rig.supervisor.sandbox == said)
        first = rig.supervisor._children[supervisor.SANDBOX].process
        assert rig.ask("stop").outcome == supervisor.STOPPED
        assert first.wait(30) == 0
        _until(lambda: rig.supervisor.sandbox == {})
        rig.up()
        _until(lambda: rig.supervisor.sandbox == said)
        rig.kill("sandbox")
        _until(lambda: rig.supervisor.sandbox == {})
        assert rig.supervisor.phase == supervisor.UP and not rig.supervisor.runs(supervisor.SANDBOX)


def test_what_cannot_be_served_now_may_be_served_later(tmp_path):
    """„unavailable" ends no broker: it refuses each program with its sentence, and of a folder somebody holds it asks again."""
    with _rig(tmp_path) as rig:
        rig.stage.order(sandbox={"says": {"event": "unavailable", "reason": "held", "message": NOT_CLEAN, "detail": "python: held"},
                                 "says_later": SERVES_BOTH})
        rig.up()
        _until(lambda: rig.supervisor.sandbox.get("event") == "unavailable")
        assert rig.supervisor.sandbox["message"] == NOT_CLEAN
        assert rig.supervisor.runs(supervisor.SANDBOX) and rig.supervisor.phase == supervisor.UP
        (rig.stage.folder / "later").touch()
        _until(lambda: rig.supervisor.sandbox == SERVES_BOTH)
        assert rig.supervisor.runs(supervisor.SANDBOX)


def test_no_start_fails_for_want_of_a_broker(tmp_path):
    """A scanner that shuts it away: Blockly needs none of it, and „Stoppen" and the next start work as ever."""
    with station_rig.Rig(tmp_path, broker=lambda control, runtime: [str(tmp_path / "weg" / "python.exe")]) as rig:
        for _ in range(2):
            rig.up()
            assert rig.supervisor.sandbox == {} and not rig.supervisor.runs(supervisor.SANDBOX)
            assert rig.ask("stop").outcome == supervisor.STOPPED
        assert _station_log(rig).count("the sandbox could not be started (FileNotFoundError)") == 2


@pytest.mark.parametrize("wanted", ["still there", "stopped meanwhile"])
def test_a_broker_that_does_not_end_holds_nobody_and_is_never_one_of_two(tmp_path, monkeypatch, wanted):
    """It empties the account's one folder at its end, which can take seconds, and a driver can hold a killed process. The
    next one waits for that; the supervisor's one thread, which every „Stoppen" needs, does not."""
    with _rig(tmp_path) as rig:
        rig.stage.order(sandbox={"says": {"event": "ready", "message": "alt"}, "ignores_shutdown": True})
        rig.up()
        _until(lambda: rig.supervisor.sandbox.get("message") == "alt")
        old = rig.supervisor._children[supervisor.SANDBOX].process
        really, wait, waited, asked = old.kill, old.wait, [], []

        def watched(*bound):
            waited.append(threading.current_thread().name)
            return wait(*bound)
        monkeypatch.setattr(old, "wait", watched)
        monkeypatch.setattr(old, "kill", lambda: asked.append(1))
        assert rig.ask("stop").outcome == supervisor.STOPPED and old.poll() is None and asked == []
        rig.stage.order(sandbox={"says": {"event": "ready", "message": "neu"}})
        rig.up()
        assert rig.supervisor._children[supervisor.SANDBOX].process is old and asked == [1]
        if wanted == "stopped meanwhile":
            assert rig.ask("stop").outcome == supervisor.STOPPED
        really()
        if wanted == "still there":
            _until(lambda: rig.supervisor.sandbox.get("message") == "neu")
        else:
            _until(lambda: not rig.supervisor.runs(supervisor.SANDBOX))
            assert len(rig.stage.journal("sandbox", "starts")) == 1
        assert "station-supervisor" not in waited
