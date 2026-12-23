# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The product's supervisor with stand-in children, for the tests of the station (spec C, C4-08a). Everything it starts
is ended when the ``with`` ends, on every way out."""

from __future__ import annotations

import os
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import station_children  # noqa: E402
from edubotics_proc import log_drain  # noqa: E402  (station_children put native/engine on the path)
from edubotics_runtime.logger import SINK  # noqa: E402
from edubotics_station import protokoll, school_proxy, supervisor  # noqa: E402

WITHIN_S = 30.0          # the stand-ins say their first word 0.1 s after their start on a workstation


class Hops:
    """What the supervisor tells the front's hops, in its order."""

    def __init__(self, stage: station_children.Stage) -> None:
        self._stage = stage
        self.secrets: list = []

    def open(self, secret: str) -> None:
        self.secrets.append(secret)
        self._stage.note("hops", "open")

    def tier_event(self, event: dict) -> None:
        self._stage.note("hops", event["event"], event=event)

    def close(self) -> None:
        self._stage.note("hops", "close")


class Place:
    """This PC, as a start needs it."""

    def __init__(self) -> None:
        self.in_use_by = None
        self.refuses = None
        self.takes_s = 0.0
        self.prepared = 0
        self.gone = 0

    def take(self):
        return self.in_use_by

    def environment(self) -> dict:
        return {**os.environ, "EDUBOTICS_ROBOT_TYPE": "v1_studio"}

    def prepare(self) -> supervisor.Prepared:
        time.sleep(self.takes_s)
        self.prepared += 1
        if self.refuses:
            raise supervisor.Refused(self.refuses)
        return supervisor.Prepared(self.environment(), [{"path": "cam-a", "role": "scene"}], "legacy")

    def tier_gone(self) -> None:
        self.gone += 1


class Rig:
    """One station's supervisor. ``orders`` as in ``station_children.Stage.order``: ``robot={…}`` says how that child
    behaves."""

    def __init__(self, folder: Path, *, has_arm_link=True, has_capture=True, place=None, hops=None, tier=None,
                 **orders) -> None:
        self.stage = station_children.Stage(folder / "stage")
        self.stage.order(**orders)
        self.place = place or Place()
        self.protokoll = protokoll.Protokoll(folder / "logs")
        self.supervisor = supervisor.Supervisor(
            hops or Hops(self.stage), self.place, self.protokoll,
            arm_link=station_children.ArmLink(self.stage.folder) if has_arm_link else None,
            capture=station_children.Capture(self.stage.folder) if has_capture else None,
            tier=tier or station_children.tier_argv(self.stage.folder))
        self.processes: dict = {}
        spawned = self.supervisor._spawn

        def watched(name, *details, **more):
            child = spawned(name, *details, **more)
            self.processes[child.process.pid] = child.process
            return child
        self.supervisor._spawn = watched

    def __enter__(self) -> "Rig":
        self._look_up = school_proxy.SCHOOL_PROXY.look_up
        self.looked_up = []

        def look_up():
            self.looked_up.append(time.monotonic())
            return self._look_up()
        school_proxy.SCHOOL_PROXY.look_up = look_up
        self._stderr, sys.stderr = sys.stderr, self.protokoll.tee(sys.stderr, "station")          # as the station does
        self.supervisor.start()
        return self

    def __exit__(self, *exc) -> None:
        school_proxy.SCHOOL_PROXY.look_up = self._look_up
        self.supervisor.leave(session_end=True)
        for process in list(self.processes.values()):
            process.kill()
        for process in list(self.processes.values()):
            process.wait(WITHIN_S)
        log_drain.drain(SINK.pending)
        sys.stderr = self._stderr

    def ask(self, what: str, within_s: float = WITHIN_S) -> supervisor.Answer:
        return self.supervisor.ask(what).result(within_s)

    def up(self) -> "Rig":
        answer = self.ask("start")
        assert answer.outcome == supervisor.STARTED, (answer, self.stage.journal(), self.log())
        return self

    def wait_for(self, *phases, within_s: float = WITHIN_S) -> None:
        end = time.monotonic() + within_s
        while self.supervisor.phase not in phases:
            assert time.monotonic() < end, f"{self.supervisor.phase}, not {phases}: {self.stage.journal()}"
            time.sleep(0.005)

    def kill(self, who: str) -> None:
        """The newest process of a kind dies, as at a crash or „Task beenden“."""
        self.processes[self.stage.journal(who, "starts")[-1]["pid"]].kill()

    def freeze(self, who: str) -> None:
        import signal

        os.kill(self.stage.journal(who, "starts")[-1]["pid"], signal.SIGSTOP)

    def alive(self) -> int:
        return sum(process.poll() is None for process in self.processes.values())

    def log(self) -> list:
        """The ring, once the station's own last lines are in it."""
        log_drain.drain(SINK.pending)
        return [line for _, line in self.protokoll.since(0)]


def order_of(journal: list, *wanted) -> list:
    """The ``(who, what)`` of a journal that are in ``wanted``, by the clock."""
    return [(entry["who"], entry["what"]) for entry in sorted(journal, key=lambda entry: entry["at"])
            if (entry["who"], entry["what"]) in wanted]
