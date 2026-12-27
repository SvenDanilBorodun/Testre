# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A camera that hangs, is slow or gives nothing is never called one that works (spec C, C4-10 (b), C4-10b (e)).

The product's ``Operations`` in this process, on the cameras of a simulated PC, with the seconds of its watch over the calls
into the drivers (``Cameras.tick``) counted by a thread of the test as ``__main__`` does. A bound of 30 s is two here.
"""

from __future__ import annotations

import multiprocessing
from pathlib import Path
import random
import sys
import threading
import time
import types

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
from capture_rig import PREAMBLE, Ingest, wait_until  # noqa: E402
import fake_pc  # noqa: E402
from edubotics_capture import bridge, mf_devices, opencv, ops, roles, texts_de, watch  # noqa: E402  (fake_pc put native/capture on the path)
from edubotics_capture import cameras as camera_owner  # noqa: E402
from edubotics_capture.today import camera_bridge, scene_split  # noqa: E402

pytestmark = pytest.mark.stack
SCENE = "Szenen-Kamera"


class App:
    """The capture process without its pipes. It ends itself when two looks a second apart find it worth ending: ``ended``.
    ``ends`` is set by one such look: nothing that works or may work has a moment in which it seems not to."""

    def __init__(self, *cameras: fake_pc.Camera, **roles_of) -> None:
        self.pc, self.said, self.ingest = fake_pc.PC(*cameras), [], Ingest()
        self.list_answers = threading.Event()
        self.list_answers.set()
        reader, self._sink = multiprocessing.Pipe(duplex=False)
        threading.Thread(target=self._drain, args=(reader,), daemon=True).start()
        self.cameras = camera_owner.Cameras(self.pc.open_source, self._list, self.pc.why_not, lambda: False)
        self.kit = fake_pc.entries(roles.Roles(), self.pc, **roles_of)
        self.ends, self.ended, self._over = threading.Event(), threading.Event(), threading.Event()
        self.operations = ops.Operations(lambda event, **fields: self.said.append({"event": event, **fields}), self.cameras, self._sink,
                                         opencv.Verdict(""))
        threading.Thread(target=self._tick, daemon=True).start()

    @staticmethod
    def _drain(reader) -> None:
        while True:
            try:
                reader.recv_bytes()
            except (EOFError, OSError):
                return

    def _list(self) -> list:
        self.list_answers.wait()
        return self.pc.plugged()

    def _tick(self) -> None:
        was_worth_it = False
        while not self._over.wait(camera_owner.TICK_S):
            self.cameras.tick()
            is_worth_it = self.operations.is_worth_ending()
            if is_worth_it:
                self.ends.set()
            if is_worth_it and was_worth_it:
                self.ended.set()
            was_worth_it = is_worth_it

    def lesson(self, profile: str = "legacy") -> None:
        self.does("bridge_start", ingest_port=self.ingest.port, preamble=PREAMBLE, roles=self.kit,
                  used=[entry["role"] for entry in self.kit], profile=profile)

    def does(self, event: str, **fields) -> None:
        """The thread that hears the station waits for nobody: a millisecond, 0.6 s on a machine that was held up, and 2 s for
        the shortest call that hangs."""
        begun = time.monotonic()
        self.operations.do({"event": event, **fields})
        assert time.monotonic() - begun < 1.5, event

    def __enter__(self) -> "App":
        return self

    def __exit__(self, *exc) -> None:
        self._over.set()
        self.list_answers.set()
        for camera in self.pc.cameras:
            camera.over.set()
            camera.let_go.set()
        lesson = self.operations._bridge
        self.operations.do({"event": "bridge_stop"})
        self.ingest.close()
        for worker in lesson.workers if lesson else ():
            worker.join(10)
        self.cameras.plugged = sys.exit          # the end of the looking thread, once no camera waits for a look any more
        self._sink.close()                       # as the station's end, and the writer finds it so with the next picture
        self.operations.previews._outbox.end(0)

    def of(self, role: str) -> dict:
        states = [said for said in list(self.said) if said["event"] == "state"]
        return next((camera for camera in (states[-1]["cameras"] if states else []) if camera["role"] == role), {})

    def wait_for(self, role: str, within_s: float = 30.0, **fields) -> dict:
        return wait_until(lambda: found if (found := self.of(role)).items() >= fields.items() else None, within_s,
                          lambda: f"{role} is {self.of(role)}, not {fields}")


@pytest.fixture
def short(monkeypatch):
    monkeypatch.setattr(camera_owner, "HUNG_S", 2)


def test_a_read_that_does_not_come_back_is_no_camera_that_streams(short):
    camera = fake_pc.Camera("tower", fps=30.0)
    with App(camera, scene=camera) as app:
        app.lesson()
        app.ingest.wait_for(1, 5)
        camera.hangs = True
        said = app.wait_for("scene", state=camera_owner.HUNG)
        assert said["message"] == texts_de.CAPTURE_HUNG_DE.format(role=SCENE)
        assert app.said[-1]["ok"] is False and app.ended.wait(5), "and nothing is lost by another process"


def test_the_list_and_the_camera_that_fail_together_are_said(short):
    """One sick hub does both. The camera's last word had been „streams“, and it stayed so for ever."""
    camera = fake_pc.Camera("tower", fps=30.0, read_s=0.2)
    with App(camera, scene=camera) as app:
        app.lesson()
        app.ingest.wait_for(1, 5)
        app.list_answers.clear()
        camera.silent = True
        app.wait_for("scene", state=bridge.SILENT, message=texts_de.CAPTURE_SILENT_DE.format(role=SCENE))
        assert app.ended.wait(10)


def test_a_camera_that_hangs_and_is_plugged_in_elsewhere_is_still_one_that_hangs(short):
    """What ``CAPTURE_HUNG_DE`` asks for. The role had the new link, the call that hung the old one: „streams“, no pictures."""
    camera = fake_pc.Camera("tower", fps=30.0)
    with App(camera, scene=camera) as app:
        app.lesson()
        app.ingest.wait_for(1, 5)
        camera.hangs = True
        time.sleep(0.2)
        app.pc.pull(camera)
        time.sleep(1.2)
        app.pc.plug(camera, 4)
        wait_until(lambda: any(said["event"] == "camera_is" for said in app.said))
        app.wait_for("scene", state=camera_owner.HUNG)
        assert app.ended.wait(5)


def test_a_list_that_does_not_come_back_holds_nobody_who_hears_the_station(short):
    """The lock of the bridge was held around it: the watch over what hangs waited too, no event was heard, nothing was said."""
    camera = fake_pc.Camera("tower", fps=30.0)
    with App(camera, scene=camera) as app:
        wait_until(lambda: app.operations._watch._done)
        app.list_answers.clear()
        app.lesson()
        app.does("scan"), app.does("preview_start", number=1, device="x", arrived=1), app.does("preview_stop", number=1)
        app.does("roles", roles=app.kit, used=["scene"], profile="legacy")
        assert app.ended.wait(15)
        answer = wait_until(lambda: next((said for said in app.said if said["event"] == "scan_result"), None))
        assert answer["message"] == texts_de.CAMERAS_UNLISTED_DE and answer["cameras"] == []


def test_a_list_that_takes_longer_than_a_try_may_costs_no_camera(monkeypatch):
    """No camera can be tried before it. The time for it was over by then, in every process anew."""
    monkeypatch.setattr(camera_owner, "HUNG_S", 4)
    monkeypatch.setattr(bridge, "TRIED_S", 3.0)
    camera = fake_pc.Camera("tower", fps=30.0)
    with App(camera, scene=camera) as app:
        wait_until(lambda: app.operations._watch._done)
        app.list_answers.clear()
        app.lesson()
        assert not app.ended.wait(6.0)
        app.list_answers.set()
        app.ingest.wait_for(1, 5)
        assert not app.ended.is_set()


def test_no_event_waits_at_all():
    """``App.does`` tells only a wait for a call that hangs, since a machine may be held up. Not at each of three times."""
    camera = fake_pc.Camera("tower", fps=30.0)
    with App(camera, scene=camera) as app:
        kit = {"roles": app.kit, "used": ["scene"], "profile": "legacy"}
        one = {"device": camera.link(), "arrived": camera.arrived}
        events = {"scan": {}, "roles": kit, "preview_start": one, "preview_stop": {}, "probe": one,
                  "bridge_start": {"ingest_port": app.ingest.port, "preamble": PREAMBLE, **kit}, "bridge_stop": {}}
        assert set(events) == set(app.operations._does)
        for event, fields in events.items():
            took = []
            for number in range(3):              # of a preview: the station gives none twice
                begun = time.monotonic()
                which = {"number": number} if event.startswith("preview") else {}
                app.operations.do({"event": event, **which, **fields})
                took.append(time.monotonic() - begun)
            assert min(took) < 0.5, (event, took)


def test_a_question_that_hangs_gives_no_sign_of_life(short, monkeypatch):
    """The station ends a process that says nothing for half a minute. One that works at it goes on saying so."""
    monkeypatch.setattr(camera_owner, "OPEN_HUNG_S", 4)
    monkeypatch.setattr(ops, "SIGN_S", 0.2)
    camera = fake_pc.Camera("tower", hangs=True)
    with App(camera, scene=camera) as app:
        wait_until(lambda: app.operations._watch._done)
        app.does("probe", device=camera.link(), arrived=camera.arrived)
        assert app.ended.wait(20)

        def signs() -> int:
            return len([said for said in app.said if said["event"] == "working"])
        time.sleep(0.5)
        before = signs()
        assert before > 10
        time.sleep(1.0)
        assert signs() == before


def test_only_the_roles_of_the_next_lesson_are_asked_for(short):
    """The wrist's camera is switched off, and nobody can say which one it is: that keeps nobody from working."""
    camera = fake_pc.Camera("tower", fps=30.0)
    with App(camera, scene=camera) as app:
        lost = {**app.kit[0], "role": "gripper", "path": "gone", "sure": roles.NOBODY}
        app.does("roles", roles=[*app.kit, lost], used=["scene"], profile="tower_v1")
        assert app.said[-1]["event"] == "state" and app.said[-1]["ok"] is True and app.said[-1]["cameras"] == []
        app.does("roles", roles=[*app.kit, lost], used=["scene", "gripper"], profile="tower_v1")
        assert app.said[-1]["ok"] is False and app.said[-1]["message"] == texts_de.CAPTURE_CHOOSE_DE.format(role="Handgelenk-Kamera")
        app.does("roles", roles=[{**lost, "role": "scene"}], used=["scene"], profile="tower_v1")
        assert app.said[-1]["message"] == texts_de.CAPTURE_CHOOSE_DE.format(role="Turm-Kamera"), "as the page calls it"


def test_what_a_lesson_uses_is_settled_at_its_start(short):
    camera = fake_pc.Camera("tower", fps=30.0)
    with App(camera, scene=camera) as app:
        app.does("bridge_start", ingest_port=app.ingest.port, preamble=PREAMBLE, roles=app.kit, used=["scene"], profile="tower_v1")
        app.ingest.wait_for(1, 2)
        app.does("roles", roles=app.kit, used=[], profile="legacy")          # „ohne Turm“ for the next one
        app.pc.pull(camera)
        app.wait_for("scene", state=roles.LOST, message=texts_de.CAPTURE_LOST_DE.format(role="Turm-Kamera"))
        assert app.operations._used == ["scene"] and app.operations._tower


def test_a_camera_that_works_is_not_ended_for_one_that_hangs(short):
    tower, wrist = fake_pc.Camera("tower", fps=30.0), fake_pc.Camera("wrist", fake_pc.WRIST_KIND, fps=30.0)
    with App(tower, wrist, scene=tower, gripper=wrist) as app:
        app.lesson()
        app.ingest.wait_for(1, 5), app.ingest.wait_for(0, 5)
        tower.hangs = True
        app.wait_for("scene", state=camera_owner.HUNG)
        seen = len(app.ingest.of(0))
        app.ingest.wait_for(0, seen + 60)
        assert not app.ends.is_set() and app.of("gripper")["message"] == ""
        app.does("bridge_stop")
        assert app.ended.wait(5), "the lesson is over"


def test_an_open_that_takes_its_time_is_no_crash(short, monkeypatch):
    """40 s are reported for Media Foundation; the process ended after 30, again and again, and the camera never opened. The
    student reads after 10 s that it takes long. Beside it another camera hangs: that is no reason either."""
    monkeypatch.setattr(camera_owner, "SLOW_OPEN_S", 2)
    monkeypatch.setattr(bridge, "OPENS_S", 0.5)
    lines: list = []
    monkeypatch.setattr(camera_owner._LOGGER, "info", lines.append)
    slow, sick = fake_pc.Camera("tower", fps=30.0, open_s=9.0), fake_pc.Camera("wrist", fake_pc.WRIST_KIND, fps=30.0)
    with App(slow, sick, scene=slow, gripper=sick) as app:
        monkeypatch.setattr(camera_owner, "OPEN_HUNG_S", 18)
        app.lesson()
        app.ingest.wait_for(0, 5)
        sick.hangs = True
        said = app.wait_for("scene", state=bridge.OPENING, message=texts_de.CAPTURE_SLOW_DE.format(role=SCENE))
        wait_until(lambda: [line for line in lines if texts_de.CAMERA_SLOW_DE in line])      # also of a preview and the tower's check
        assert said["fps"] == 0.0
        app.wait_for("gripper", state=camera_owner.HUNG)
        assert not app.ingest.of(1), "it is not open yet"
        app.ingest.wait_for(1, 5)
        app.wait_for("scene", state=bridge.STREAMING, message="")
        assert len(app.pc.opens) >= 1 and not app.ends.is_set()


def beside_one_that_hangs(app: App, camera: fake_pc.Camera, profile: str = "legacy") -> None:
    """A lesson in which the wrist's call never comes back; ``camera`` is the scene's."""
    app.lesson(profile)
    app.ingest.wait_for(0, 3)
    next(other for other in app.pc.cameras if other is not camera).hangs = True
    app.wait_for("gripper", state=camera_owner.HUNG)


@pytest.mark.parametrize("profile, how", [("legacy", {"first_s": 4.0}), ("tower_v1", {"first_s": 2.0, "fps": 8.0})],
                         ids=["its first read takes long", "the tower is verified first"])
def test_a_camera_that_is_open_and_has_given_no_picture_yet_is_waited_for(short, monkeypatch, profile, how):
    """Media Foundation starts a camera at its first read, and of the tower the first twenty pictures are only looked at. In
    between it was no camera that opens and none that works: the process ended itself after an open of 40 s, for ever anew."""
    scene, sick = fake_pc.Camera("tower", **{"fps": 30.0, **how}), fake_pc.Camera("wrist", fake_pc.WRIST_KIND, fps=30.0)
    scene.open_s = 6.0
    with App(scene, sick, scene=scene, gripper=sick) as app:
        monkeypatch.setattr(camera_owner, "OPEN_HUNG_S", 18)
        beside_one_that_hangs(app, scene, profile)
        assert scene not in app.pc.open or not app.ingest.of(1)
        monkeypatch.setattr(camera_owner, "HUNG_S", 18)
        app.ingest.wait_for(1, 5)
        time.sleep(1.5)
        assert not app.ends.is_set()


def test_one_silence_of_the_tower_is_one(monkeypatch):
    """Its reader and the timer of its state find out at the same moment, here for certain. Whoever told the seat second did it
    over what it had found out since: that the camera is not there any more."""
    both, real = threading.Barrier(2), camera_bridge._SceneCaptureWorker._note

    def note(worker, now):
        both.wait(10)
        real(worker, now)
    camera = fake_pc.Camera("tower")
    with App(camera, scene=camera) as app:
        lesson = bridge.Bridge(app.ingest.port, PREAMBLE, ["scene"], "tower_v1", app.cameras, app.operations._roles,
                               lambda: None, lambda cameras: None, lambda line: None)
        (tower,), seat, told = lesson.workers, lesson.seats["scene"], []
        says = seat.is_
        monkeypatch.setattr(seat, "is_", lambda state, *sentence: (told.append(state), says(state, *sentence)))
        monkeypatch.setattr(camera_bridge._SceneCaptureWorker, "_note", note)
        tower.verifier.opening(0.0), tower.verifier.opened(0.0)
        tower.verifier._fail(1.0, scene_split.FAULT_NO_FRAMES)
        threads = [threading.Thread(target=tower._note, args=(1.0,)) for _ in range(2)]
        [thread.start() for thread in threads], [thread.join(10) for thread in threads]
        assert seat.state == scene_split.FAULT_NO_FRAMES and told == [scene_split.FAULT_NO_FRAMES]


@pytest.mark.parametrize("how", ["it gives no picture", "it gives one for each open", "its plug drops out", "it does not open",
                                 "it is not plugged in", "its worker is over", "it is no tower"])
def test_beside_a_camera_that_does_not_work_nothing_is_lost(short, monkeypatch, how):
    """The other side of the rule (``test_capture_may_work.py``): then only another process gets a camera back at all."""
    if how != "its plug drops out":              # before its reader gives it up
        monkeypatch.setattr(camera_bridge, "_FIRST_FRAME_REOPEN_S", 3.0)
    monkeypatch.setattr(bridge, "TRIED_S", 6.0)
    scene, sick = fake_pc.Camera("tower", fps=30.0), fake_pc.Camera("wrist", fake_pc.WRIST_KIND, fps=30.0)
    if how == "its worker is over":
        monkeypatch.setattr(scene_split, "selftest", lambda: "broken")
    scene.silent = how in ("it gives no picture", "its plug drops out")
    scene.refuses = 0x80070020 if how == "it does not open" else 0
    if how == "it gives one for each open":
        scene.frames = [fake_pc.picture("tower"), (False, None, None)]
    if how == "it is no tower":
        scene.size = 640, 480
    with App(scene, sick, scene=scene, gripper=sick) as app:
        if how == "it is not plugged in":
            app.pc.pull(scene)
        beside_one_that_hangs(app, scene, "tower_v1" if how in ("its worker is over", "it is no tower") else "legacy")
        for _ in range(10):
            if app.ended.wait(3.7):
                return
            if how == "its plug drops out":
                app.pc.pull(scene)
                time.sleep(0.3)
                app.pc.plug(scene, 1)
        raise AssertionError("it counts for ever")


def test_a_worker_that_fails_again_and_again_is_no_camera_that_may_work(short, monkeypatch):
    """A fault of ours, not the driver's: it is tried for ever, and holds the other camera's end up no longer."""
    monkeypatch.setattr(bridge, "TRIED_S", 6.0)
    scene, sick = fake_pc.Camera("tower", fps=30.0), fake_pc.Camera("wrist", fake_pc.WRIST_KIND, fps=30.0)
    real = bridge.RoleWorker._read

    def read(worker, seat, camera):
        if worker.role == "scene":
            camera.release()
            raise RuntimeError("nobody foresaw it")
        real(worker, seat, camera)
    monkeypatch.setattr(bridge.RoleWorker, "_read", read)
    with App(scene, sick, scene=scene, gripper=sick) as app:
        beside_one_that_hangs(app, scene)
        assert app.ended.wait(10)


@pytest.mark.parametrize("profile", ["legacy", "tower_v1"])
def test_a_camera_that_works_at_its_second_try_only_is_waited_for(short, monkeypatch, profile):
    """In every process anew: a lesson without a picture, beside a camera that hangs."""
    monkeypatch.setattr(camera_bridge, "_FIRST_FRAME_REOPEN_S", 3.0)
    monkeypatch.setattr(bridge, "TRIED_S", 2.0)
    scene = fake_pc.Camera("tower", fps=30.0, open_s=1.5, silent=True, read_s=0.2)
    sick = fake_pc.Camera("wrist", fake_pc.WRIST_KIND, fps=30.0)
    with App(scene, sick, scene=scene, gripper=sick) as app:
        beside_one_that_hangs(app, scene, profile)
        wait_until(lambda: len([one for one in app.pc.opens if one[1] == "tower"]) == 2, 40.0)
        scene.silent = False
        app.wait_for("scene", state=bridge.STREAMING, within_s=15.0)
        assert not app.ended.is_set()


@pytest.mark.filterwarnings(r"ignore:Exception in thread cam-scene-tower\n:pytest.PytestUnhandledThreadExceptionWarning")  # meant
def test_a_tower_whose_worker_ends_while_it_streams_counts_no_longer(short, monkeypatch):
    """Its loop ends by an error of ours and it stays off: nobody is left who could end its try."""
    is_over, real = threading.Event(), bridge.TowerWorker._hand_over

    def hand_over(worker, *picture_of_it) -> None:
        if is_over.is_set():
            raise RuntimeError("nobody foresaw it")
        real(worker, *picture_of_it)
    monkeypatch.setattr(bridge.TowerWorker, "_hand_over", hand_over)
    scene, sick = fake_pc.Camera("tower", fps=30.0), fake_pc.Camera("wrist", fake_pc.WRIST_KIND, fps=30.0)
    with App(scene, sick, scene=scene, gripper=sick) as app:
        beside_one_that_hangs(app, scene, "tower_v1")
        app.wait_for("scene", state=bridge.STREAMING)
        assert not app.ended.is_set()
        is_over.set()
        assert app.ended.wait(10)


@pytest.mark.parametrize("profile", ["legacy", "tower_v1"])
def test_a_camera_given_up_while_windows_answers_nobody_is_waited_for_no_longer(monkeypatch, profile):
    """Its next try would say so too, and waits half a minute for the list before it."""
    monkeypatch.setattr(bridge, "TRIED_S", 3.0)
    monkeypatch.setattr(bridge, "TRIES", 1)
    camera = fake_pc.Camera("tower", fps=30.0, read_s=0.2)
    with App(camera, scene=camera) as app:
        app.lesson(profile)
        app.wait_for("scene", state=bridge.STREAMING)
        app.list_answers.clear()
        camera.silent = True
        wait_until(lambda: not app.operations._bridge.seats["scene"].may_work, 15.0)


def test_a_worker_that_fails_before_it_can_try_is_waited_for_no_longer_either(monkeypatch):
    """The time begins with the first try, and it never comes to one."""
    def fails(seat) -> bool:
        raise RuntimeError("nobody foresaw it")
    monkeypatch.setattr(bridge.Seat, "is_there", fails)
    monkeypatch.setattr(bridge, "TRIED_S", 3.0)
    camera = fake_pc.Camera("tower", fps=30.0)
    with App(camera, scene=camera) as app:
        app.lesson()
        wait_until(lambda: not app.operations._bridge.seats["scene"].may_work, 15.0)


def test_a_bridge_that_has_not_begun_has_its_cameras_before_it():
    """The preview of a camera hung; the lesson's first look is under way."""
    camera = fake_pc.Camera("tower", fps=30.0)
    with App(camera, scene=camera) as app:
        lesson = bridge.Bridge(app.ingest.port, PREAMBLE, ["scene"], "legacy", app.cameras, app.operations._roles,
                               lambda: None, lambda cameras: None, lambda line: None)
        assert lesson.has_a_camera()


@pytest.mark.parametrize("opens_s, is_said", [(2.0, False), (6.0, True)])
def test_a_camera_that_gives_nothing_yet_is_said_to_be_opening(opens_s, is_said):
    """„Alles in Ordnung“ for the first ten seconds of an open was not so. A camera that opens in two seconds is never named."""
    camera = fake_pc.Camera("tower", fps=30.0, open_s=opens_s)
    with App(camera, scene=camera) as app:
        app.lesson()
        app.wait_for("scene", state=bridge.STREAMING)
        states = [said for said in app.said if said["event"] == "state" and said["cameras"]]
        said = [state for state in states if state["message"] == texts_de.CAPTURE_SLOW_DE.format(role=SCENE)]
        assert bool(said) is is_said and all(state["ok"] is False and state["code"] == bridge.OPENING for state in said)
        assert all(state["ok"] for state in states if state not in said)


def test_a_camera_that_is_back_and_opens_slowly_is_not_called_lost(monkeypatch):
    """The student has just plugged it in again; „ausgefallen“ would have them pull it out once more."""
    monkeypatch.setattr(camera_owner, "SLOW_OPEN_S", 2)
    camera = fake_pc.Camera("tower", fps=30.0)
    with App(camera, scene=camera) as app:
        app.lesson()
        app.ingest.wait_for(1, 5)
        camera.open_s = 6.0
        app.pc.pull(camera)
        app.wait_for("scene", state=roles.LOST)
        app.pc.plug(camera, 1)
        app.wait_for("scene", state=bridge.OPENING, message=texts_de.CAPTURE_SLOW_DE.format(role=SCENE))
        app.wait_for("scene", state=bridge.STREAMING, message="")


def test_a_camera_that_is_tried_again_and_again_is_not_said_to_be_back(monkeypatch):
    """Teams has it. Each try is an open, and the page and the Protokoll keep saying what is wrong."""
    monkeypatch.setattr(bridge, "RETRY_S", 0.05)
    monkeypatch.setattr(bridge, "JUDGE_S", 0.05)
    camera = fake_pc.Camera("tower", open_s=0.3, refuses=0x80070020)
    with App(camera, scene=camera) as app:
        app.lesson()
        app.wait_for("scene", state=camera_owner.IN_USE)
        wait_until(lambda: len(app.pc.opens) > 5)
        told = [camera["state"] for said in list(app.said) if said["event"] == "state" for camera in said["cameras"]]
        assert told[told.index(camera_owner.IN_USE):] == [camera_owner.IN_USE] * (len(told) - told.index(camera_owner.IN_USE))


def test_an_open_that_never_ends_is_ended_after_its_own_bound(short, monkeypatch):
    monkeypatch.setattr(camera_owner, "OPEN_HUNG_S", 5)
    camera = fake_pc.Camera("tower", hangs=True)
    with App(camera, scene=camera) as app:
        app.lesson()
        begun = time.monotonic()
        assert app.ended.wait(20) and time.monotonic() - begun > 4.0
        assert app.wait_for("scene", state=camera_owner.HUNG)


def test_the_bounds_are_twice_what_was_seen():
    """The owner's rule. 10 s: OpenCV's wait for a picture; 40 s and more: what users report for an open; 3 s: the silence after
    which a camera is opened again, with nothing said of it before."""
    assert camera_owner.HUNG_S >= 2 * 10 and camera_owner.OPEN_HUNG_S >= 2 * 40 and bridge.DELIVERS_S > 3.0


def test_pictures_that_do_not_arrive_are_said(monkeypatch):
    """The camera works and the robot tier's end of the wire does not: the page said that all is well."""
    monkeypatch.setattr(bridge, "DELIVERS_S", 3.5)
    camera = fake_pc.Camera("tower", fps=30.0)
    with App(camera, scene=camera) as app:
        app.lesson()
        app.ingest.wait_for(1, 5)
        app.wait_for("scene", state=bridge.STREAMING)
        app.ingest.close()
        said = app.wait_for("scene", state=bridge.UNSENT)
        assert said["message"] == texts_de.CAPTURE_UNSENT_DE.format(role=SCENE) and app.said[-1]["ok"] is False


def test_a_first_picture_that_is_on_its_way_is_not_said_to_get_lost(monkeypatch):
    """The age of the last picture sent was counted from the lesson's start: a camera that opened after longer than that had its
    pictures „nicht beim Roboter“ before the first one could be made."""
    camera, real, first = fake_pc.Camera("tower", fps=30.0, open_s=bridge.DELIVERS_S + 1.0), bridge.picture.recorded, []

    def recorded(*given):
        if not first:
            first.append(time.sleep(2.2))        # a loaded PC: two of the judge's looks
        return real(*given)
    monkeypatch.setattr(bridge.picture, "recorded", recorded)
    with App(camera, scene=camera) as app:
        app.lesson()
        app.ingest.wait_for(1, 3)
        app.wait_for("scene", state=bridge.STREAMING)
        assert bridge.UNSENT not in [one["state"] for said in app.said if said["event"] == "state" for one in said["cameras"]]


@pytest.mark.parametrize("profile", ["legacy", "tower_v1"])
def test_the_first_picture_is_not_said_to_be_missing(monkeypatch, profile):
    """„Streams“ was said before the time of its picture was known: whoever looked in between read „liefert keine Bilder“. The
    thread that says it stands still here for one of the judge's looks."""
    said_by_a_thread = bridge.Seat.is_

    def is_(seat, state, *sentence):
        said_by_a_thread(seat, state, *sentence)
        if state == bridge.STREAMING:
            time.sleep(1.3)                      # a tower's reader may be away for 2 s
    monkeypatch.setattr(bridge.Seat, "is_", is_)
    camera = fake_pc.Camera("tower", fps=30.0)
    with App(camera, scene=camera) as app:
        app.lesson(profile)
        app.ingest.wait_for(1, 3)
        app.wait_for("scene", state=bridge.STREAMING)
        states = [one["state"] for said in app.said if said["event"] == "state" for one in said["cameras"]]
        assert bridge.SILENT not in states, states


def test_pictures_that_come_slowly_and_do_not_arrive_are_said_too(monkeypatch):
    """A webcam in a dark room, or a pause of the bus now and then: each pause of a second was a new beginning, and a robot that
    got nothing for a whole lesson was never said."""
    monkeypatch.setattr(bridge, "DELIVERS_S", 3.5)
    camera = fake_pc.Camera("tower", fps=0.7)
    with App(camera, scene=camera) as app:
        app.ingest.close()
        app.lesson()
        app.wait_for("scene", state=bridge.UNSENT, message=texts_de.CAPTURE_UNSENT_DE.format(role=SCENE), within_s=15.0)


def test_pictures_nobody_takes_are_said_too(monkeypatch):
    """The robot tier's end is there and stands still: connected, proved, and nothing is read any more."""
    monkeypatch.setattr(bridge, "DELIVERS_S", 3.5)
    camera = fake_pc.Camera("tower", fps=30.0)
    with App(camera, scene=camera) as app:
        app.lesson()
        app.ingest.wait_for(1, 5)
        app.ingest.takes.clear()
        assert app.wait_for("scene", state=bridge.UNSENT)["message"] == texts_de.CAPTURE_UNSENT_DE.format(role=SCENE)
        app.ingest.takes.set()
        app.wait_for("scene", state=bridge.STREAMING, message="")


@pytest.mark.parametrize("stands_still_s, grain, at_least", [
    (0.3, 0, 30_000), (0.45, 0, 30_000),
    pytest.param(0.95, 20, 195_000, marks=pytest.mark.skipif(
        sys.platform == "linux", reason="Linux gives a socket no more than its own ceiling, and is no student's PC"))])
def test_a_robot_tier_that_stands_still_for_a_moment_misses_no_picture(stands_still_s, grain, at_least):
    """GitHub's Windows let it stand still for 0.25 to 0.40 s several times in a lesson (C5-01). Two cameras; the time of each
    picture is held against the one before, over three such moments. Small ones for less than half a second the receiving side alone
    holds; a second, which is what the recorder waits, of detailed ones needs all of the sender's (``bridge.KEPT_BYTES``)."""
    tower, wrist = (fake_pc.Camera(name, kind, fps=30.0, frames=[fake_pc.picture(name, grain=grain)])
                    for name, kind in (("tower", fake_pc.TOWER_KIND), ("wrist", fake_pc.WRIST_KIND)))
    with App(tower, wrist, scene=tower, gripper=wrist) as app:
        app.lesson()
        app.ingest.wait_for(1, 10), app.ingest.wait_for(0, 10)
        first = {cam_id: len(app.ingest.of(cam_id)) for cam_id in (0, 1)}
        for _ in range(3):
            app.ingest.takes.clear()
            time.sleep(stands_still_s)
            app.ingest.takes.set()
            time.sleep(0.8)
        for cam_id in (0, 1):
            taken = [frame.capture_ns for frame in app.ingest.of(cam_id)[first[cam_id]:]]
            assert len(app.ingest.of(cam_id)[-1].jpeg) > at_least and len(taken) > 60
            assert max(b - a for a, b in zip(taken, taken[1:])) < 0.15e9, (cam_id, [round((b - a) / 1e6) for a, b in zip(taken, taken[1:])])


def test_a_loose_plug_of_the_v1_s_comes_back_by_itself():
    """Each of its two is the only one of its model: out and in again, quickly, several times, in its socket and in another."""
    tower, wrist = fake_pc.Camera("tower", fps=30.0), fake_pc.Camera("wrist", fake_pc.WRIST_KIND, fps=30.0)
    with App(tower, wrist, scene=tower, gripper=wrist) as app:
        app.lesson()
        app.ingest.wait_for(1, 5), app.ingest.wait_for(0, 5)
        for socket, pause in ((1, 0.0), (1, 0.3), (1, 1.2), (4, 0.3), (4, 0.0), (1, 0.7)):
            app.pc.pull(tower)
            time.sleep(pause)
            app.pc.plug(tower, socket)
            time.sleep(0.4)
        seen = len(app.ingest.of(1))
        app.ingest.wait_for(1, seen + 30)
        app.wait_for("scene", state=bridge.STREAMING, message="")
        names = {fake_pc.picture("tower"): "tower", fake_pc.picture("wrist"): "wrist"}
        assert {names[frame.jpeg] for frame in app.ingest.of(1)} == {"tower"}
        assert {names[frame.jpeg] for frame in app.ingest.of(0)} == {"wrist"}
        assert roles.NOBODY not in [said["sure"] for said in app.said if said["event"] == "camera_is"]


def test_a_role_that_moved_says_so_while_the_lesson_runs(monkeypatch):
    """Found again by its model in another socket, it may be another one of that model nobody ever saw beside it: the page says
    the move for as long as this lesson has the camera. In its own socket there is nothing to say; the next lesson begins anew."""
    lines: list = []
    monkeypatch.setattr(ops._LOGGER, "info", lines.append)
    camera = fake_pc.Camera("tower", fps=30.0)
    moved = texts_de.CAPTURE_REBOUND_DE.format(role=SCENE)
    with App(camera, scene=camera) as app:
        app.lesson()
        app.wait_for("scene", state=bridge.STREAMING, message="")
        app.pc.pull(camera), app.pc.plug(camera, 1)
        time.sleep(3.0)
        app.wait_for("scene", state=bridge.STREAMING, message="")
        app.pc.pull(camera), app.pc.plug(camera, 4)
        app.wait_for("scene", state=bridge.STREAMING, message=moved)
        (state,) = [said for said in app.said if said["event"] == "state"][-1:]
        assert (state["ok"], state["message"]) == (True, moved), "the picture is there: a warning and no fault"
        time.sleep(2.5)
        assert app.wait_for("scene", state=bridge.STREAMING)["message"] == moved
        camera.luma = 10
        app.wait_for("scene", state=bridge.STREAMING, message=texts_de.CAPTURE_TOO_DARK_DE.format(role=SCENE))
        camera.luma = 130                        # what somebody can do something about comes first
        app.wait_for("scene", state=bridge.STREAMING, message=moved)
        assert [line for line in lines if moved in line] == ["[WARNUNG] " + moved], "once in the Protokoll"
        app.pc.pull(camera), app.pc.plug(camera, 1)
        app.wait_for("scene", state=bridge.STREAMING, message="")
        app.pc.pull(camera), app.pc.plug(camera, 5)
        app.wait_for("scene", state=bridge.STREAMING, message=moved)
        found = [said for said in app.said if said["event"] == "camera_is"][-1]
        app.kit = [{**app.kit[0], **{key: found[key] for key in ("path", "arrived", "sure")}}]        # as the station keeps it
        app.lesson()
        app.wait_for("scene", state=bridge.STREAMING, message="")


@pytest.mark.parametrize("waits", ["moved", "no MJPG", "opening", "dark"])
def test_what_somebody_can_do_something_about_is_said_first_of_all_cameras(monkeypatch, waits):
    """The page has room for one sentence. „Steckt jetzt an einem anderen Anschluss“ stood there for the whole lesson, and nobody
    read that the other camera sees too little light."""
    monkeypatch.setattr(bridge, "OPENS_S", 0.5)
    how = {"no MJPG": {"fourcc": "YUY2"}, "opening": {"open_s": 15.0}, "dark": {"luma": 10}}.get(waits, {})
    tower, wrist = fake_pc.Camera("tower", fps=30.0, **how), fake_pc.Camera("wrist", fake_pc.WRIST_KIND, fps=30.0)
    if waits == "opening":
        wrist.refuses = mf_devices.E_ACCESSDENIED
    says, first = {
        "moved": (texts_de.CAPTURE_REBOUND_DE, texts_de.CAPTURE_TOO_DARK_DE),
        "no MJPG": (texts_de.CAPTURE_UNCOMPRESSED_DE, texts_de.CAPTURE_TOO_DARK_DE),
        "opening": (texts_de.CAPTURE_SLOW_DE, texts_de.CAPTURE_PRIVACY_DE),
        "dark": (texts_de.CAPTURE_TOO_DARK_DE, texts_de.CAPTURE_LOST_DE)}[waits]         # one that is gone before one that is dark
    with App(tower, wrist, scene=tower, gripper=wrist) as app:
        def page() -> str:
            return [said for said in app.said if said["event"] == "state"][-1]["message"]
        app.lesson()
        if waits == "moved":
            app.wait_for("scene", state=bridge.STREAMING, message="")
            app.pc.pull(tower), app.pc.plug(tower, 6)
        app.wait_for("scene", message=says.format(role=SCENE))
        if waits != "opening":
            wait_until(lambda: page() == says.format(role=SCENE))
            if waits == "dark":
                app.pc.pull(wrist)
            wrist.luma = 10
        wait_until(lambda: page() == first.format(role="Handgelenk-Kamera"))
        assert app.of("scene")["message"] == says.format(role=SCENE), "it is still so, and each camera has its own"


def test_a_camera_no_look_can_prove_is_not_opened_and_says_so(monkeypatch):
    camera = fake_pc.Camera("tower", fps=30.0)
    with App(camera, scene=camera) as app:
        times = app.cameras._plugged
        app.cameras._plugged = lambda: [device._replace(arrived=0) for device in times()]
        app.lesson()
        said = app.wait_for("scene", state=camera_owner.UNTIMED)
        assert said["message"] == texts_de.CAPTURE_UNTIMED_DE.format(role=SCENE) and app.pc.opens == []
        app.cameras._plugged = times
        app.ingest.wait_for(1, 2)


# ── what Windows does not say ────────────────────────────────────────────────────────────────────────────────

def test_a_list_windows_did_not_give_is_not_an_empty_one(monkeypatch):
    """Two of one model were gone in it, and came back as two that nobody can tell apart."""
    monkeypatch.setattr(watch, "LOOK_S", 0.1)
    one, two = fake_pc.Camera("one", fps=30.0), fake_pc.Camera("two", fps=30.0)
    with App(one, two, scene=one, gripper=two) as app:
        app.lesson()
        app.ingest.wait_for(1, 5), app.ingest.wait_for(0, 5)

        def fails() -> list:
            raise OSError(0x800705AA, "no resources")
        app.cameras._plugged = fails
        done = app.operations._watch._done
        wait_until(lambda: app.operations._watch._done > done + 5)
        with pytest.raises(OSError):
            app.operations._watch.look()
        app.does("scan")
        answer = wait_until(lambda: next((said for said in app.said if said["event"] == "scan_result"), None))
        assert answer["message"] == texts_de.CAMERAS_UNLISTED_DE, "nor is it said that there is none"
        app.cameras._plugged = app._list
        app.operations._watch.look()
        seen = len(app.ingest.of(1)), len(app.ingest.of(0))
        app.ingest.wait_for(1, seen[0] + 5), app.ingest.wait_for(0, seen[1] + 5)
        assert not [said for said in app.said if said["event"] == "camera_is"]


def test_a_role_goes_by_the_last_list_when_windows_gives_none():
    camera, looks = fake_pc.Camera("tower"), []
    pc, rules = fake_pc.PC(camera), roles.Roles()
    rules.assign(fake_pc.entries(rules, pc, scene=camera), pc.plugged(), 0.0)

    def fails() -> list:
        looks.append(1)
        raise OSError("Windows does not say")
    seat = bridge.Seat("scene", False, None, rules, fails)
    assert seat.is_there() and looks == [1] and seat.state == bridge.OPENING
    rules.look([], 1.0)
    assert not seat.is_there() and seat.state == roles.LOST


def test_a_second_look_that_fails_leaves_no_camera_open():
    camera = fake_pc.Camera("tower")
    pc, looks = fake_pc.PC(camera), []

    def plugged() -> list:
        looks.append(1)
        if len(looks) == 2:
            raise OSError("Windows does not say")
        return pc.plugged()
    owner = camera_owner.Cameras(pc.open_source, plugged, pc.why_not, lambda: False)
    with pytest.raises(camera_owner.Unavailable):
        owner.open(pc.plugged()[0], False, threading.Event())
    assert len(pc.opens) == 1 and pc.open == {}, "another program could not have it, and nor could we"
    owner.open(pc.plugged()[0], False, threading.Event()).release()


# ── the queue ────────────────────────────────────────────────────────────────────────────────────────────────

TOWER_PICTURE = fake_pc.picture("tower", 1920, 1080)


class Tower:
    """Its verifier with the two that call it, under a clock of its own: the timer, every half second, and the reader."""

    def __init__(self, streams_s: float = 1.0, every: float = 1 / 30, picture=TOWER_PICTURE) -> None:
        self.verifier, self.now, self.ticks_at, self.picture = bridge.new_verifier(), 100.0, 100.5, picture
        self.verifier.opening(self.now), self.verifier.opened(self.now)
        self.streams(streams_s, every)

    def looks(self) -> None:
        self.verifier.tick(self.now)
        self.ticks_at = self.now + camera_bridge.STATE_TIMER_S

    def gives(self) -> bool:
        self.last = self.now
        return self.verifier.frame(self.now, self.picture)

    def streams(self, seconds: float, every: float = 1 / 30) -> None:
        """Pictures, the first one now."""
        end = self.now + seconds
        while self.now < end:
            self.gives()
            self.passes(every)

    def passes(self, seconds: float) -> None:
        end = self.now + seconds
        while self.ticks_at <= end:
            self.now = self.ticks_at
            self.looks()
        self.now = end

    def stands_still(self, seconds: float) -> None:
        """All of it: no timer looks meanwhile."""
        self.now += seconds
        self.ticks_at = max(self.ticks_at, self.now)

    @property
    def is_open(self) -> bool:
        return self.verifier.state == scene_split.STATE_STREAMING


@pytest.mark.parametrize("still_s", [2.2, 4.0, 9.0])
@pytest.mark.parametrize("first", ["timer", "reader"])
def test_a_standstill_is_no_silence_of_the_tower(first, still_s):
    """The PC stood still for longer than ``SILENCE_S``. The tower was closed with its next picture in the hand, and the lesson
    had none for some seconds more."""
    tower = Tower()
    tower.stands_still(still_s)
    if first == "timer":
        tower.looks()
    assert tower.gives() and tower.is_open
    tower.streams(3.0)
    assert tower.is_open


@pytest.mark.parametrize("phase", [0.01, 0.2, 0.49])
@pytest.mark.parametrize("still_s, stays", [(2.2, True), (2.45, True), (4.0, False), (9.0, False)])
def test_a_read_that_waits_is_a_silence_after_the_second_look(still_s, stays, phase):
    """Only the reader stands: that is what a silent camera looks like, and nobody can tell the two apart."""
    tower = Tower()
    tower.ticks_at = tower.last + phase
    tower.passes(tower.last + still_s - tower.now)
    assert tower.is_open is stays and tower.gives() is stays


def test_a_pc_that_stands_still_again_and_again_keeps_its_tower():
    """The timer is late each time: it goes by the picture in between, not by how often it had to wait."""
    tower = Tower()
    for _ in range(20):
        tower.stands_still(2.2)
        tower.looks()
        assert tower.gives() and tower.is_open


DECODED = np.zeros((1080, 1920, 3), np.uint8)


@pytest.mark.parametrize("still_s", [1.1, 1.8, 2.4, 4.0, 9.0])
@pytest.mark.parametrize("first", ["timer", "reader"])
@pytest.mark.parametrize("every, picture", [(1 / 30, TOWER_PICTURE), (1 / 7.5, TOWER_PICTURE), (1 / 30, DECODED)], ids=["30 a second", "in a dim room", "no MJPG"])
def test_a_standstill_while_the_tower_is_proven_makes_it_no_other_camera(every, picture, first, still_s):
    """Its twenty pictures have three seconds. One standstill among them was „zu dunkel“, and where the box is ticked there is no
    second try: the tower's profile went off."""
    for proven in (1, 10, 19):
        tower = Tower((proven - 0.5) * every, every, picture)
        tower.stands_still(still_s)
        if first == "timer":
            tower.looks()
        tower.streams(20 * every, every)
        assert tower.is_open, (proven, tower.verifier.fault)


def test_a_hiccup_before_it_does_not_use_the_pause_up():
    tower = Tower(0.1)
    for pause_s in (0.6, 4.0):
        tower.passes(pause_s) if pause_s < 1 else tower.stands_still(pause_s)
        tower.streams(0.1)
    tower.streams(1.0)
    assert tower.is_open


def test_each_open_of_the_tower_has_its_own_pause():
    tower = Tower(0.3)
    for _ in range(3):
        tower.stands_still(4.0)
        tower.streams(1.0)
        assert tower.is_open
        tower.passes(4.0)
        assert not tower.is_open
        tower.verifier.opening(tower.now), tower.verifier.opened(tower.now)
        tower.streams(0.3)


@pytest.mark.parametrize("still_s", [0.0, 4.0])
@pytest.mark.parametrize("every, picture", [(1 / 6, TOWER_PICTURE), (0.99, TOWER_PICTURE), (1.2, TOWER_PICTURE), (2.6, TOWER_PICTURE), (1 / 8, DECODED), (1.2, DECODED)])
def test_a_camera_that_is_too_slow_for_a_tower_is_none_after_a_standstill_either(every, picture, still_s):
    """Each of its own pauses may be as long as a standstill, and it has twenty of them."""
    tower = Tower(2.5 * every, every, picture)
    tower.stands_still(still_s)
    tower.streams(40 * every, every)
    assert tower.verifier.state == scene_split.STATE_FAULT


def test_the_box_of_the_tower_is_ticked_while_the_pc_stands_still():
    """The probe, which has one try and no timer."""
    now, given = [100.0], []

    def picture() -> tuple:
        given.append(now[0])
        now[0] += 1 / 30 + (2.6 if len(given) == 5 else 0.0)
        return True, TOWER_PICTURE
    device = types.SimpleNamespace(read=picture, release=lambda: None, mode=None)
    assert camera_bridge.probe_scene_camera(0, clock=lambda: now[0], sleep=lambda seconds: None, open_device=lambda index: device,
                                            new_verifier=bridge.new_verifier) == ""


def test_a_tower_that_is_silent_is_still_said_to_be():
    for tower, reads in ((Tower(), False), (Tower(), True)):
        while tower.is_open and tower.now - tower.last < 5.0:
            tower.passes(0.05)
            if reads:                            # a cable that is out: each read comes back at once, without a picture
                tower.verifier.frame(tower.now, None)
        assert not tower.is_open and tower.verifier.fault == scene_split.FAULT_NO_FRAMES
        assert scene_split.SILENCE_S <= tower.now - tower.last <= scene_split.SILENCE_S + 2 * camera_bridge.STATE_TIMER_S + 0.05


class Driver:
    """A camera whose driver goes on while nobody reads, under a clock of its own: up to ``keeps`` pictures lie ready, the first
    ones after the last read, and each knows when it was taken (``CAP_PROP_POS_MSEC``)."""
    mode = None

    def __init__(self, monkeypatch, every: float = 1 / 30, keeps: int = 3) -> None:
        self.now, self.every, self.keeps = 1000.0, every, keeps
        self.next, self.ready, self.taken, self.freezes, self.reads = 1000.0, [], 0.0, 0.0, 0
        self.says = lambda taken: 1000.0 * (taken - 990.0)       # its own clock, in ms
        self.costs = 0.0                         # what a read takes though a picture lies ready
        monkeypatch.setattr(camera_owner, "time", types.SimpleNamespace(monotonic=lambda: self.now))
        monkeypatch.setattr(camera_owner.capture_clock, "capture_clock_ns", lambda: int(self.now * 1e9))
        owner = camera_owner.Cameras(lambda at, tower: self, lambda: [], lambda link: "", lambda: False)
        self.camera = camera_owner.Camera(owner, mf_devices.Device("x", "x"), self)

    def passes(self, seconds: float) -> None:
        self.now += seconds
        while self.next <= self.now:
            if len(self.ready) < self.keeps:
                self.ready.append(self.next)
            self.next += self.every

    def read(self) -> tuple:
        self.reads += 1
        assert self.reads < 10_000, "it never comes back"
        frozen, self.freezes = self.freezes, 0.0
        self.passes(frozen or max(self.costs, 0.0 if self.ready else self.next - self.now))
        self.taken = self.ready.pop(0)
        return True, self.taken, None

    def sample_ms(self) -> float:
        return self.says(self.taken)

    def ages(self, count: int) -> list:
        """How old each picture is that the lesson gets, at the time it is given as its own."""
        return [self.now - self.camera.read()[1] for _ in range(count)]


@pytest.mark.parametrize("keeps", [3, 8])
@pytest.mark.parametrize("still_s", [0.7, 2.2, 4.0, 9.0])
@pytest.mark.parametrize("where", ["in a read", "between two"])
def test_no_picture_from_before_a_standstill_gets_the_time_after_it(monkeypatch, where, still_s, keeps):
    """The reader nearly always stands in OpenCV when the PC stops. What the driver took then lay ready after it, and the
    recorder placed it beside the arm of seconds later."""
    driver = Driver(monkeypatch, keeps=keeps)
    driver.ages(10)
    driver.freezes, begun = still_s if where == "in a read" else 0.0, driver.now
    driver.passes(0.0 if where == "in a read" else still_s)
    assert max(driver.ages(30)) < (0.1 if still_s > 1 else 0.51)
    assert driver.now - begun < still_s + 1.2, "and it goes on at once"


@pytest.mark.parametrize("jitters_s", [0.02, 0.033, 0.1, 0.2])
def test_a_camera_whose_clock_jitters_gives_no_old_picture_either(monkeypatch, jitters_s):
    """A small step back is none: at 33 ms one standstill in nine let an old one through."""
    for seed in range(100):
        driver, dice = Driver(monkeypatch), random.Random(seed)
        driver.says = lambda taken: 1000.0 * (taken - 990.0 + dice.uniform(-jitters_s, jitters_s))
        driver.ages(10)
        driver.freezes, before = 4.0, driver.reads
        assert max(driver.ages(30)) < 0.1, seed
        assert driver.reads - before <= 30 + 1 + driver.keeps, "and loses no other"


@pytest.mark.parametrize("costs", [0.02, 0.1])
def test_a_pc_that_is_still_busy_after_it_lets_no_old_one_through_either(monkeypatch, costs):
    """Whoever stood still has a lot to do. Each of the five that lie ready costs it some time."""
    driver = Driver(monkeypatch, keeps=5)
    driver.ages(10)
    driver.freezes, driver.costs = 4.0, costs
    assert max(driver.ages(5)) < 1.0


@pytest.mark.parametrize("says, loses", [(lambda taken: 0.0, 0), (lambda taken: 1000.0 * (taken - (900.0 if taken < 1003.0 else 1003.0)), 0),
                                         (lambda taken: 1000.0 * (taken - (900.0 if taken < 1003.0 else 903.9)), camera_owner.KEPT)],
                         ids=["it says nothing", "it begins anew", "it slept too"])
def test_a_camera_whose_clock_is_worth_nothing_goes_on_after_a_standstill(monkeypatch, says, loses):
    driver = Driver(monkeypatch)
    driver.says = says
    driver.ages(10)
    driver.freezes, over = 4.0, driver.now + 4.0
    before = driver.reads
    driver.ages(1)
    assert driver.reads - before <= 1 + driver.keeps + loses and driver.now - over < camera_bridge.STATE_TIMER_S
    before = driver.reads
    driver.ages(60)
    assert driver.reads - before == 60, "once, and never again"


def test_a_slow_camera_loses_no_picture(monkeypatch):
    """One picture in 2.5 s: as long between two as a standstill, and each as young as any."""
    driver = Driver(monkeypatch, every=2.5)
    begun = driver.now
    driver.ages(20)
    assert driver.now - begun <= 20 * 2.5
    driver.says = lambda taken: 0.0
    begun = driver.now
    driver.ages(20)
    assert driver.now - begun <= 20 * 2.5, "nor does one without a clock"


def test_a_read_that_failed_over_the_standstill_lets_no_old_one_in_either(monkeypatch):
    """The 10 s of a read may be over when the PC goes on."""
    driver, read = Driver(monkeypatch), Driver.read
    driver.ages(10)
    driver.passes(0.0), driver.ready.clear()
    monkeypatch.setattr(Driver, "read", lambda self: (self.passes(11.0), (False, None, None))[1])
    assert driver.camera.read()[0] is False
    monkeypatch.setattr(Driver, "read", read)
    assert max(driver.ages(30)) < 0.1


def test_how_far_our_clock_runs_from_media_foundation_s(monkeypatch):
    """Bench HC-2 reads it in the log: 0 at the first picture, then what one clock gained on the other."""
    camera = fake_pc.Camera("tower", fps=100.0)
    pc = fake_pc.PC(camera)
    owner = camera_owner.Cameras(pc.open_source, pc.plugged, pc.why_not, lambda: False)
    opened = owner.open(pc.plugged()[0], False, threading.Event())
    ours_ms, theirs_ms = [90_000.0], [1_000.0]
    monkeypatch.setattr(camera_owner.capture_clock, "capture_clock_ns", lambda: int(ours_ms[0] * 1e6))
    monkeypatch.setattr(fake_pc.Source, "sample_ms", lambda self: theirs_ms[0])
    opened.read()
    assert opened.clocks_ms == 0.0
    ours_ms[0], theirs_ms[0] = ours_ms[0] + 400, theirs_ms[0] + 200
    opened.read()
    assert opened.clocks_ms == pytest.approx(200), "a clock at half the speed"
    opened.release()


def test_a_camera_that_was_silent_loses_no_picture():
    """The reader stood in OpenCV: there is nothing old in the queue."""
    camera = fake_pc.Camera("tower", silent=True, read_s=1.5)
    pc = fake_pc.PC(camera)
    owner = camera_owner.Cameras(pc.open_source, pc.plugged, pc.why_not, lambda: False)
    opened = owner.open(pc.plugged()[0], False, threading.Event())
    assert opened.read()[0] is False
    camera.silent = False
    assert opened.read()[0] is True and opened._source.reads == 1
    opened.release()
