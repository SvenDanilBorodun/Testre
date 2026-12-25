# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Real calibrations of a simulated kit, and a PC whose accounts measure them (spec C, C4-11).

Each record is what the real ``arm_check.run`` or ``camera_only.run`` answers over ``autocal_sim``'s kit; two measurements of
one kit differ by the second they were made in, as two real ones would. ``Pc`` is one kit root on ``fake_ntfs``'s disk:
``start`` is what the robot tier does at a start of that account, ``measure`` and ``skip`` what today's service writes.
"""

from __future__ import annotations

import contextlib
import datetime
import functools
import json
import math
import os
from pathlib import Path
import sys
from unittest import mock

REPO = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(REPO / "native" / part) for part in ("engine", "protocol")]
import reference_paths  # noqa: E402

SERVER = Path(reference_paths.abspath(reference_paths.SERVER_PACKAGE_PARENT))
sys.path[:0] = [str(SERVER), str(SERVER / "test")]
import fake_ntfs  # noqa: E402
from edubotics_proc import kit_calib  # noqa: E402
from edubotics_robot import kit_state  # noqa: E402

V1, SIZE = "v1_studio", (1920, 1080)
A, B = fake_ntfs.A, fake_ntfs.B
C = A.rpartition("-")[0] + "-1003"


@functools.cache
def _arm_check(kind: str, seed: int, quiet: bool, sag: float) -> str:
    import autocal_sim
    import test_autocal_arm_check as real

    options = real.QUIET if quiet else autocal_sim.Options()
    kit, rng = real._sag_kit(kind, sag) if sag else real._kit(kind, options, seed)
    result = real._run(kind, kit, rng, real.NO_DROOP if sag else options)
    return json.dumps(result.calibration)                    # „null“ where a gate refused this kit


def an_arm_check(at: str = "2026-11-20T09:00:00Z", kind: str = "v1", seed: int = 3, quiet: bool = True, sag: float = 0.0) -> dict:
    found = json.loads(_arm_check(kind, seed, quiet, sag))
    return found and {**found, "created_utc": at}


@functools.cache
def _camera_only(kind: str, trial: int, source: str, shift_mm: float, f_px: float) -> str:
    import autocal_sim
    import numpy
    import test_autocal_camera_only as real
    from physical_ai_server.workflow.autocal import camera_only

    kit, options = real._kit(kind, trial)
    turn = numpy.array([math.cos(trial), math.sin(trial)])
    kit.mat = {**kit.mat, "dxy": numpy.asarray(kit.mat["dxy"]) + shift_mm / 1000 * turn}
    kit.cam.f = f_px or kit.cam.f
    frames = autocal_sim.mat_check_frames(kit, kit.cam, kit.mat, numpy.random.default_rng([11, trial, 3]), options,
                                          n=camera_only.SKIP_FRAMES)
    return json.dumps(camera_only.run(
        frames, real._lens(kit.cam), profile_id=autocal_sim.PROFILE[kind], profile="tower_v1", camera_streaming=True,
        camera_profile_id=real.CAM_ID, lens_source=source, created_utc=real.UTC).record)


def a_skip_s_record(at: str = "2026-11-29T08:00:00Z", kind: str = "v1", trial: int = 0, source: str = "handheld",
                shift_mm: float = 0.0, f_px: float = 0.0) -> dict:
    found = json.loads(_camera_only(kind, trial, source, shift_mm, f_px))
    return found and {**found, "created_utc": at}


class Control:
    """The tier's end of its channel, as far as the choice uses it."""

    def __init__(self) -> None:
        self.sent: list = []

    def send(self, event: str, **fields) -> None:
        self.sent.append({"event": event, **json.loads(json.dumps(fields))})


class Pc:
    """One PC, one arm, several accounts. ``now`` is what its clock says, whatever the time really is."""

    def __init__(self, folder: Path, disk) -> None:
        self.disk, self.root = disk, Path(folder) / "EduBoticsStation" / "kit"
        self.now = datetime.datetime(2026, 12, 24, 8)
        disk.account = kit_calib.ADMINISTRATORS
        kit_calib.apply_installer_acl(self.root)
        self.words: dict = {}

    def folder(self, sid: str) -> Path:
        self.disk.account = sid
        return kit_calib.ensure_own_folder(self.root, sid, True)

    def file(self, sid: str, name: str) -> Path:
        return self.root / "calib" / sid / kit_calib.CALIBRATION / name

    def plug(self, arm) -> None:
        """This arm's board has said who it is; ``None``: it has no number, or nobody has heard it yet."""
        from physical_ai_server.workflow.autocal import store

        store.connected(arm)

    def start(self, sid: str) -> dict:
        """What the tier says of its choice."""
        self.words[sid] = kit_state.Account(self.folder(sid), V1).choose()
        return self.words[sid]

    def utc(self) -> str:
        self.now += datetime.timedelta(minutes=10)
        return self.now.strftime("%Y-%m-%dT%H:%M:%SZ")

    def store(self, sid: str):
        from physical_ai_server.workflow.autocal import store

        return store.Store(str(self.folder(sid)))

    def of_the_arm(self, record: dict) -> dict:
        from physical_ai_server.workflow.autocal import store

        return store.measured_with(record, store.board())

    def measure(self, sid: str, **how) -> dict:
        """As ``service._solve`` ends."""
        record = self.of_the_arm(an_arm_check(self.utc(), **how))
        self.store(sid).write(record)
        self.store(sid).discard_camera_only()
        return record

    def skip(self, sid: str, **how) -> dict:
        """As ``service.skip_arm_check`` ends."""
        record = self.of_the_arm(a_skip_s_record(self.utc(), **how))
        self.store(sid).write_camera_only(record)
        self.store(sid).retire_arm_check()
        return record

    def stopped_while_saving(self, sid: str, kind: str = "arm_check", made=lambda record: record, **how) -> dict:
        """The store has written it whole, another program has the file it is to replace, and the robot is stopped: what the
        real store leaves behind then."""
        record = made(self.of_the_arm({"arm_check": an_arm_check, "camera_only": a_skip_s_record}[kind](self.utc(), **how)))
        store = self.store(sid)

        def gone(*_):
            raise SystemExit
        with mock.patch.object(os, "replace", gone), mock.patch.object(os, "unlink", lambda path: None), \
                contextlib.suppress(SystemExit):
            (store.write if kind == "arm_check" else store.write_camera_only)(record)
        return record

    def waits_in(self, sid: str) -> list:
        """What never came to its place there."""
        folder = self.file(sid, "x").parent
        names = sorted(os.listdir(folder)) if folder.exists() else []
        return [json.loads((folder / name).read_text("utf-8")) for name in names
                if name.endswith(".tmp") and name.startswith((".arm_check.json.", ".camera_only.json."))
                and not any(note.startswith(f".{name}.") and note.endswith(".void") for note in names)]

    def fails_while_saving(self, sid: str) -> None:
        """A scanner has the new file until after the last try: the step fails, the student is told, and the file stays."""
        def held(path, *_, **__):
            error = PermissionError(13, "held", str(path))
            error.winerror = 32
            raise error
        with mock.patch.object(os, "replace", held), mock.patch.object(os, "unlink", held), contextlib.suppress(PermissionError):
            self.store(sid).write(self.of_the_arm(an_arm_check(self.utc())))

    def lies_in(self, sid: str) -> dict:
        """What of the two kinds is there."""
        return {kind: json.loads(self.file(sid, name).read_text("utf-8")) for kind, name in kit_calib.RECORDS.items()
                if self.file(sid, name).exists()}

    def reads(self, sid: str):
        """The calibration the node of this account works with, ``None`` without one."""
        got = self.store(sid).read_baseline(V1, SIZE)
        return got.data if got.status == "ok" else None

    def aside(self, sid: str) -> list:
        folder = self.file(sid, "x").parent
        return sorted(name for name in os.listdir(folder) if ".superseded-" in name or ".rejected-" in name) if folder.exists() else []
