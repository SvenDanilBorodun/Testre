# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What the recorder gets of a camera (spec C, C4-10b (b) to (g), its acceptance 2 to 9).

The product's bridge in this process, on the cameras of a simulated PC, against a listener that proves itself as the robot
tier's does. Times are the real ones: a camera's silence is three seconds.
"""

from __future__ import annotations

import contextlib
from pathlib import Path
import sys
import threading
import time

import cv2
import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
from capture_rig import PREAMBLE, Ingest, wait_until  # noqa: E402
import fake_pc  # noqa: E402
from edubotics_capture import bridge as bridge_module  # noqa: E402  (fake_pc put native/capture on the path)
from edubotics_capture import cameras as camera_owner  # noqa: E402
from edubotics_capture import mf_devices, picture, roles, texts_de, watch  # noqa: E402
from edubotics_capture.today import camera_bridge, capture_clock, scene_split  # noqa: E402

pytestmark = pytest.mark.stack


class Running:
    """A bridge with its PC. ``roles_of``: ``{role: camera}``."""

    def __init__(self, *cameras, profile: str = "legacy", ingest=None, **roles_of) -> None:
        self.pc = fake_pc.PC(*cameras)
        self.ingest = ingest or Ingest()
        self.said: list = []
        self.changes: list = []
        self.states: list = []
        self.cameras = camera_owner.Cameras(self.pc.open_source, self.pc.plugged, self.pc.why_not, lambda: False)
        self.roles = roles.Roles()
        self.watch = watch.Watch(self.cameras, self.roles, self.changes.append)
        self.roles.assign(fake_pc.entries(self.roles, self.pc, **roles_of), None, time.monotonic())
        self.bridge = bridge_module.Bridge(self.ingest.port, PREAMBLE, list(roles_of), profile, self.cameras, self.roles,
                                           self.watch.look, self._report, self.said.append)

    def _report(self, states: list) -> None:
        self.states.append((time.monotonic(), {state["role"]: state for state in states}))

    def __enter__(self) -> "Running":
        self.watch.start()
        self.watch.look()
        self.bridge.start()
        return self

    def __exit__(self, *exc) -> None:
        for camera in self.pc.cameras:
            camera.let_go.set()
        self.bridge.stop()
        self.ingest.close()
        assert self.pc.opened_twice == []
        wait_until(lambda: not self.pc.open, why=lambda: f"{list(self.pc.open)} are still open")
        self.cameras.plugged = sys.exit          # the end of the looking thread, which the product's process never needs

    def wait_for_state(self, role: str, within_s: float = 30.0, **fields) -> dict:
        def found():
            state = self.states[-1][1].get(role, {}) if self.states else {}
            return state if all(state.get(name) == value for name, value in fields.items()) else None
        return wait_until(found, within_s, lambda: f"{role} never was {fields}: {self.states[-3:]} {self.said}")


def cut(jpeg: bytes) -> bytes:
    return jpeg[:-300]


def without_tables(jpeg: bytes) -> bytes:
    """As many webcams send it: motion JPEG may leave the Huffman tables out."""
    at, out = 2, jpeg[:2]
    while jpeg[at + 1] != 0xDA:
        length = int.from_bytes(jpeg[at + 2:at + 4], "big")
        if jpeg[at + 1] != 0xC4:
            out += jpeg[at:at + 2 + length]
        at += 2 + length
    return out + jpeg[at:]


def turned(jpeg: bytes) -> bytes:
    """With the EXIF orientation „turn by 180 degrees“."""
    exif = b"Exif\0\0MM\0*\0\0\0\x08\0\x01\x01\x12\0\x03\0\0\0\x01\0\x03\0\0\0\0\0\0"
    return jpeg[:2] + b"\xff\xe1" + (len(exif) + 2).to_bytes(2, "big") + exif + jpeg[2:]


def pixels(jpeg: bytes):
    return cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)


# ── the picture ──────────────────────────────────────────────────────────────────────────────────────────────

def test_a_640x480_mjpg_frame_reaches_the_bus_unchanged():
    """Acceptance 2. It was decoded and encoded again: one lossy step more in every picture a policy learns from."""
    camera = fake_pc.Camera("wrist", fake_pc.WRIST_KIND)
    with Running(camera, gripper=camera) as running:
        frames = running.ingest.wait_for(0, 20)
    assert {frame.jpeg for frame in frames} == {fake_pc.picture("wrist")}


@pytest.mark.parametrize("bad", [cut(fake_pc.picture("x")), fake_pc.picture("x", 1280, 720), b"GARBAGE!", b"", b"\xff\xd8\xff\xd9"])
def test_a_cut_or_wrong_size_jpeg_never_reaches_the_bus(bad):
    """Acceptance 3, on the camera's side; ``test_capture_ingest.py`` has the ingest's."""
    good = fake_pc.picture("good")
    camera = fake_pc.Camera("wrist", fps=50.0, frames=[good, bad, bad, good, bad, good])
    with Running(camera, gripper=camera) as running:
        running.ingest.wait_for(0, 10)
        (reader,) = running.bridge.workers
        wait_until(lambda: reader.refused == 3)
        wait_until(lambda: running.states and running.states[-1][1]["gripper"]["dropped"] >= 3)
    assert {frame.jpeg for frame in running.ingest.of(0)} == {good}


def test_a_camera_whose_every_picture_is_damaged_is_not_a_silent_one():
    """The cable, not another program: the student is told which."""
    camera = fake_pc.Camera("wrist", fps=30.0)
    with Running(camera, gripper=camera) as running:
        running.ingest.wait_for(0, 3)
        camera.cuts = True
        said = running.wait_for_state("gripper", state=bridge_module.DAMAGED)
        assert said["message"] == texts_de.CAPTURE_DAMAGED_DE.format(role="Handgelenk-Kamera")
        camera.cuts = False
        running.wait_for_state("gripper", state="streaming", message="")


@pytest.mark.parametrize("fourcc", ["MJPG", "YUY2"])
def test_another_size_is_cut_to_the_recorded_shape_and_encoded_once(fourcc):
    """1280 x 720 loses its sides, as the arm container's camera node cuts it, and is never stretched."""
    wide = np.full((720, 1280, 3), 128, np.uint8)
    wide[:, :160] = wide[:, -160:] = (0, 0, 255)
    cv2.circle(wide, (640, 360), 200, (255, 255, 255), -1)
    jpeg = cv2.imencode(".jpg", wide, [cv2.IMWRITE_JPEG_QUALITY, 98])[1].tobytes()
    frame = jpeg if fourcc == "MJPG" else (True, None, wide)
    camera = fake_pc.Camera("wrist", size=(1280, 720), fourcc=fourcc, fps=30.0, frames=[frame])
    with Running(camera, gripper=camera) as running:
        got = running.ingest.wait_for(0, 5)[-1].jpeg
        warned = running.wait_for_state("gripper", state="streaming")["message"]
    assert picture.is_whole(got, (640, 480))
    image = pixels(got)
    white = np.argwhere(image[:, :, 0] > 230)
    height, width = np.ptp(white[:, 0]), np.ptp(white[:, 1])
    assert abs(height - 267) < 6 and abs(width - height) < 4, "a circle stays one"
    assert image[:, :3, 2].mean() < 170, "the red sides are gone"
    assert warned == ("" if fourcc == "MJPG" else texts_de.CAPTURE_UNCOMPRESSED_DE.format(role="Handgelenk-Kamera"))


def test_a_camera_that_leaves_the_huffman_tables_out_is_readable_for_everybody():
    """Motion JPEG allows it and many webcams do it. OpenCV reads such a picture; a strict reader shows nothing. The scan's
    bytes stay the camera's."""
    bare = without_tables(fake_pc.picture("bare"))
    assert b"\xff\xc4" not in bare[:700]
    camera = fake_pc.Camera("wrist", frames=[bare])
    with Running(camera, gripper=camera) as running:
        got = running.ingest.wait_for(0, 3)[-1].jpeg
    assert picture.STANDARD_TABLES in got and got.replace(picture.STANDARD_TABLES, b"") == bare
    assert (pixels(got) == pixels(fake_pc.picture("bare"))).all()


def test_a_picture_nobody_may_turn():
    """The recorder and the cloud ignore an EXIF orientation, a browser follows it: the page would show another picture than
    the dataset holds. What goes out has none, and is the picture as the sensor saw it."""
    camera = fake_pc.Camera("wrist", frames=[turned(fake_pc.picture("oben"))])
    with Running(camera, gripper=camera) as running:
        got = running.ingest.wait_for(0, 3)[-1].jpeg
    assert got == fake_pc.picture("oben")


def test_a_picture_of_another_size_is_turned_by_nobody_either():
    image = np.zeros((720, 1280, 3), np.uint8)
    image[:360] = 255
    jpeg = cv2.imencode(".jpg", image)[1].tobytes()
    camera = fake_pc.Camera("wrist", size=(1280, 720), fps=30.0, frames=[turned(jpeg)])
    with Running(camera, gripper=camera) as running:
        got = pixels(running.ingest.wait_for(0)[-1].jpeg)
    assert got[:200].mean() > 250 and got[280:].mean() < 5, "what was up is up"


def test_a_tower_s_picture_is_turned_by_nobody_either():
    upright = fake_pc.picture("oben", 1920, 1080)
    camera = fake_pc.Camera("tower", fps=30.0, frames=[turned(upright)])
    with Running(camera, profile="tower_v1", scene=camera) as running:
        assert running.ingest.wait_for(16)[-1].jpeg == upright
        outside = running.ingest.wait_for(1)[-1].jpeg
    assert outside == picture.encoded(scene_split.outside_from_jpeg(upright), bridge_module.CAPTURE_JPEG_QUALITY)


@pytest.mark.parametrize("sampling, restart", [(0x211111, 0), (0x221111, 0), (0x111111, 0), (0x211111, 8)])
def test_every_subsampling_and_restart_markers_pass_unchanged(sampling, restart):
    """Webcams send 4:2:2, some with a restart marker every few blocks: 0xFF bytes inside the scan are no end."""
    image = np.random.default_rng(1).integers(0, 255, (480, 640, 3), np.uint8)
    jpeg = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 90, cv2.IMWRITE_JPEG_SAMPLING_FACTOR, sampling,
                                        cv2.IMWRITE_JPEG_RST_INTERVAL, restart])[1].tobytes()
    assert (b"\xff\xd3" in jpeg) == bool(restart)
    camera = fake_pc.Camera("wrist", frames=[jpeg])
    with Running(camera, gripper=camera) as running:
        assert running.ingest.wait_for(0, 3)[-1].jpeg == jpeg


@pytest.mark.parametrize("made", [cut(fake_pc.picture("x")), fake_pc.picture("x", 1280, 720), None])
def test_what_is_made_here_is_looked_at_again_before_it_goes_out(made, monkeypatch):
    """Whole when it was read, and not what came of it: neither a picture of the wrong size nor a cut one leaves this process."""
    camera = fake_pc.Camera("wrist", fps=30.0)
    recorded = picture.recorded
    with Running(camera, gripper=camera) as running:
        running.ingest.wait_for(0, 2)
        monkeypatch.setattr(picture, "recorded", lambda *given: made)
        sender = running.bridge._senders[0]
        refused = sender.refused
        wait_until(lambda: sender.refused > refused + 5)
        monkeypatch.setattr(picture, "recorded", recorded)
        seen = len(running.ingest.of(0))
        running.ingest.wait_for(0, seen + 3)
        assert {frame.jpeg for frame in running.ingest.of(0)} == {fake_pc.picture("wrist")}


def test_two_pictures_glued_together_are_none():
    """The end of one was lost, and the next one began in it: an end, a size and a header like any other's."""
    good, next_one = fake_pc.picture("x"), fake_pc.picture("y")
    glued = good[:len(good) // 2] + next_one
    assert scene_split.jpeg_complete(glued) and scene_split.jpeg_size(glued) == picture.SIZE
    camera = fake_pc.Camera("wrist", fps=30.0, frames=[glued, glued, good])
    with Running(camera, gripper=camera) as running:
        assert running.ingest.wait_for(0, 3)[0].jpeg == good
        assert running.wait_for_state("gripper", state="streaming", dropped=2)


def test_a_lost_packet_is_found_in_a_picture_that_counts_its_rows():
    """With restart markers; without them it decodes, and nobody knows but a strict decoder. Eight lost at once are none."""
    image = cv2.imdecode(np.frombuffer(fake_pc.picture("x"), np.uint8), cv2.IMREAD_COLOR)
    counted = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_RST_INTERVAL, 40])[1].tobytes()
    markers = [at for at in range(len(counted) - 1) if counted[at] == 0xFF and 0xD0 <= counted[at + 1] <= 0xD7]
    assert len(markers) > 20 and picture.is_whole(counted, picture.SIZE)
    for first in range(len(markers) - 3):
        for lost in (1, 2, 3):
            damaged = counted[:markers[first]] + counted[markers[first + lost]:]
            assert scene_split.jpeg_complete(damaged) and not picture.is_whole(damaged, picture.SIZE), (first, lost)


def test_why_pictures_are_refused_is_in_the_log(monkeypatch):
    """A webcam that counts its restart markers in its own way has every picture refused, for good. To the student it is
    „damaged“; whoever helps has to read by what, and once."""
    lines: list = []
    monkeypatch.setattr(bridge_module._LOGGER, "warning", lines.append)
    counted = cv2.imencode(".jpg", np.zeros((480, 640, 3), np.uint8), [cv2.IMWRITE_JPEG_RST_INTERVAL, 40])[1].tobytes()
    backwards = counted.replace(b"\xff\xd1", b"\xff\xd7")
    camera = fake_pc.Camera("wrist", fps=30.0, frames=[backwards, backwards, cut(counted), fake_pc.picture("x", 800, 600), backwards, counted])
    with Running(camera, gripper=camera) as running:
        assert running.ingest.wait_for(0, 1)[0].jpeg == counted
    refused = [line.partition("refuses a picture: ")[2] for line in lines if line.startswith("cam-gripper refuses")]
    assert refused == ["its restart markers do not count up: a piece is missing, or this camera counts them in its own way",
                       "it has no end", "it is 800x600, not 640x480"]


@pytest.mark.parametrize("damaged, says", [(lambda jpeg: jpeg[:len(jpeg) // 2] + jpeg, "another picture begins inside it")])
def test_nothing_of_a_damaged_tower_picture_is_used(monkeypatch, damaged, says):
    """The lesson's picture is cut out of it and encoded anew: whole, whatever the tower's was."""
    lines: list = []
    monkeypatch.setattr(bridge_module._LOGGER, "warning", lines.append)
    good = fake_pc.picture("tower", 1920, 1080)
    camera = fake_pc.Camera("tower", fps=30.0, frames=[good] * 20 + [damaged(good)] * 5 + [good])
    with Running(camera, profile="tower_v1", scene=camera) as running:
        wait_until(lambda: running.bridge.workers[0]._refusals.count >= 5)
        seen = len(running.ingest.of(1))
        running.ingest.wait_for(1, seen + 5)
        one = {frame.jpeg for frame in running.ingest.of(1)}
        assert len(one) == 1 and {frame.jpeg for frame in running.ingest.of(16)} == {good}
    assert [line for line in lines if says in line]


def test_a_picture_in_several_scans_is_one_picture_too():
    """A camera may send its colours one after the other: more markers than one, and nothing wrong with it."""
    def scan(components: int, data: bytes) -> bytes:
        return b"\xff\xda" + (6 + 2 * components).to_bytes(2, "big") + bytes([components]) + b"\0" * (2 * components + 3) + data
    header = (b"\xff\xd8\xff\xc0\x00\x11\x08" + (480).to_bytes(2, "big") + (640).to_bytes(2, "big") + b"\x03" + b"\0" * 9)
    assert picture.is_whole(header + scan(1, b"brightness") + scan(1, b"blue") + scan(1, b"red") + b"\xff\xd9", picture.SIZE)
    assert picture.is_whole(header + scan(3, b"a\xff\0b\xff\xd0c") + b"\xff\xff\xd9", picture.SIZE), "what may stand in a scan"
    assert not picture.is_whole(header + scan(3, b"cut") + header[2:] + scan(3, b"the next") + b"\xff\xd9", picture.SIZE)
    progressive = cv2.imencode(".jpg", np.zeros((480, 640, 3), np.uint8), [cv2.IMWRITE_JPEG_PROGRESSIVE, 1])[1].tobytes()
    assert picture.is_whole(progressive, picture.SIZE)


def test_a_picture_says_nothing_beside_itself():
    """What a camera writes into its pictures besides the picture, a serial number for one, stays here."""
    jpeg = fake_pc.picture("x")
    beside = [b"\xff\xfe\x00\x0fSERIAL-123456", b"\xff\xe4\x00\x08VENDOR", b"\xff\xef\x00\x06LAST"]
    said = jpeg[:2] + b"\xff\xe0\x00\x10JFIF\0\x01\x01\0\0\x01\0\x01\0\0" + b"\xff\xee\x00\x0eAdobe\0\x64\0\0\0\0\x01" + b"".join(beside)
    said += jpeg[2:]
    plain = picture.plain(said)
    assert not any(segment in plain for segment in beside)
    assert b"Adobe" in plain and b"JFIF" in plain, "how its colours are meant"
    decoded = [cv2.imdecode(np.frombuffer(one, np.uint8), cv2.IMREAD_COLOR) for one in (said, plain)]
    assert np.array_equal(*decoded)


# ── the time ─────────────────────────────────────────────────────────────────────────────────────────────────

def test_the_stamp_is_the_after_read_clock(monkeypatch):
    """Acceptance 7. Media Foundation's own time of a picture never leaves the process."""
    stamps: list = []
    clock = capture_clock.capture_clock_ns
    monkeypatch.setattr(capture_clock, "capture_clock_ns", lambda: stamps.append((threading.current_thread().name, clock())) or stamps[-1][1])
    ends: list = []
    read = fake_pc.Source.read

    def noted(self):
        got = read(self)
        ends.append(clock())
        return got
    monkeypatch.setattr(fake_pc.Source, "read", noted)
    camera = fake_pc.Camera("wrist", fps=60.0)
    with Running(camera, gripper=camera) as running:
        sent = [frame.capture_ns for frame in running.ingest.wait_for(0, 30)]
    of_the_reader = [stamp for name, stamp in stamps if name == "cam-gripper"]
    assert set(sent) <= set(of_the_reader)
    for stamp in sent:
        assert min(stamp - end for end in ends if end <= stamp) < 20_000_000, "taken right after the read"


def test_a_slow_derivation_never_delays_the_stamps(monkeypatch):
    """Acceptance 6: 40 ms for each tower picture at 30 a second. The read thread goes on in the camera's time; what is not
    derived is counted, and the rate falls for everybody to see."""
    derive = scene_split.outside_from_jpeg

    def slowly(jpeg):
        time.sleep(0.040)
        return derive(jpeg)
    monkeypatch.setattr(scene_split, "outside_from_jpeg", slowly)
    camera = fake_pc.Camera("tower", fps=30.0)
    stamps: list = []
    put = bridge_module.Mailbox.put
    monkeypatch.setattr(bridge_module.Mailbox, "put", lambda self, item: stamps.append(item[2]) or put(self, item))
    with Running(camera, profile="tower_v1", scene=camera) as running:
        running.ingest.wait_for(1, 60)
        state = running.wait_for_state("scene", state="streaming")
        wait_until(lambda: running.states[-1][1]["scene"]["dropped"] > 5)
        state = running.states[-1][1]["scene"]
    gaps = np.diff(stamps[30:80]) / 1e6
    assert abs(np.median(gaps) - 1000 / 30) < 1.0, gaps
    assert 8 < state["fps"] < 27, state


@pytest.mark.parametrize("reads", [{"read_s": 0.0}, {"read_s": 2.0}])
def test_a_silent_camera_is_reopened_after_three_seconds(reads):
    """Acceptance 5: 3.0 s and one read after its last picture, however its reads fail; it was a hundred seconds. (Media
    Foundation's read of a silent camera takes ten; two make the same point.)"""
    camera = fake_pc.Camera("wrist", fps=60.0, **reads)
    with Running(camera, gripper=camera) as running:
        running.ingest.wait_for(0, 20)
        camera.silent = True
        begun = time.monotonic()
        wait_until(lambda: len(running.pc.opens) == 2)
        took = time.monotonic() - begun
        assert 2.9 < took < 3.0 + 2 * reads["read_s"] + 1.0, took
        assert running.wait_for_state("gripper", state="silent")["message"] == texts_de.CAPTURE_SILENT_DE.format(
            role="Handgelenk-Kamera")
        camera.silent = False
        seen = len(running.ingest.of(0))
        running.ingest.wait_for(0, seen + 5)
        assert running.wait_for_state("gripper", state="streaming")["message"] == ""
        assert "[INFO] " + texts_de.CAPTURE_BACK_DE.format(role="Handgelenk-Kamera") in running.said


@pytest.mark.parametrize("profile, cam_id", [("legacy", 1), ("tower_v1", 1)])
def test_a_camera_that_begins_slowly_is_waited_for(monkeypatch, profile, cam_id):
    """Acceptance 4c, and past it: its first picture comes after 12 s, which is one failed read of OpenCV's 10 s and a second
    one. Today's tower was opened again after the first, for ever. Here 10 s are 3.4, more than the 3 s of a later silence."""
    assert camera_bridge._FIRST_FRAME_REOPEN_S == scene_split.FIRST_FRAME_WAIT_S == 10.0
    monkeypatch.setattr(camera_bridge, "_FIRST_FRAME_REOPEN_S", 3.4)
    monkeypatch.setattr(scene_split, "FIRST_FRAME_WAIT_S", 3.4)
    camera = fake_pc.Camera("tower", fps=30.0, first_s=4.0, read_s=3.4)
    with Running(camera, profile=profile, scene=camera) as running:
        running.ingest.wait_for(cam_id, 3)
        assert len(running.pc.opens) == 1


def test_a_picture_that_is_too_old_is_not_sent():
    """The recorder would place it at another moment than it was taken (``ClockMap``). After a connection that broke, the
    camera goes on with what is new."""
    camera = fake_pc.Camera("wrist", fps=60.0)
    with Running(camera, gripper=camera) as running:
        running.ingest.wait_for(0, 5)
        port = running.ingest.port
        running.ingest.close()
        time.sleep(1.5)
        running.pc.pull(camera)                  # its last picture lies there, older and older
        time.sleep(1.0)
        running.ingest = again = Ingest(port=port)
        wait_until(lambda: again.connections)
        time.sleep(0.5)
        assert again.frames == [] and running.bridge._senders[0].refused <= 2, "it is judged once, not without end"
        running.pc.plug(camera, 1)
        frame = again.wait_for(0)[0]
        assert capture_clock.capture_clock_ns() - frame.capture_ns < 2 * bridge_module.STALE_NS


# ── the roles ────────────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("profile", ["legacy", "tower_v1"])
def test_a_replug_in_another_order_never_shows_a_camera_in_another_one_s_role(profile):
    """Acceptance 4 through the whole bridge: the scene's camera goes, the wrist's moves to the first place in Windows' list,
    and comes back as the second."""
    tower, wrist = fake_pc.Camera("tower"), fake_pc.Camera("wrist", fake_pc.WRIST_KIND)
    with Running(tower, wrist, profile=profile, scene=tower, gripper=wrist) as running:
        running.ingest.wait_for(1, 5), running.ingest.wait_for(0, 5)
        running.pc.pull(tower)
        said = running.wait_for_state("scene", state=roles.LOST)
        assert said["message"] == texts_de.CAPTURE_LOST_DE.format(role="Szenen-Kamera" if profile == "legacy" else "Turm-Kamera")
        opened = len(running.pc.opens)
        time.sleep(3.0)
        assert len(running.pc.opens) == opened, "nothing is opened while it is away"
        running.pc.plug(tower, 1)
        seen = len(running.ingest.of(1))
        running.ingest.wait_for(1, seen + 5)
        assert {name for link, name, _ in running.pc.opens if link == tower.link()} == {"tower"}
        names = {0: "wrist", 1: "tower"}
        if profile == "legacy":
            assert all(frame.jpeg == fake_pc.picture(names[frame.cam_id]) for frame in running.ingest.frames)
        assert [(known.role, known.path, known.sure) for known in running.changes] == [("scene", tower.link(), roles.COUNTED)]


def test_a_list_that_changes_while_a_camera_opens_is_not_believed():
    """The hand is faster than OpenCV: between our look and its own the first camera was pulled, and the position named the
    wrist's."""
    tower, wrist = fake_pc.Camera("tower"), fake_pc.Camera("wrist", fake_pc.WRIST_KIND)
    pc = fake_pc.PC(tower, wrist)
    seen, link = pc.plugged()[0], tower.link()
    owner = camera_owner.Cameras(pc.open_source, pc.plugged, pc.why_not, lambda: False)

    def pulled() -> None:
        if tower.socket is not None:
            pc.pull(tower)
    pc.while_opening = pulled
    with pytest.raises(camera_owner.Unavailable) as refused:
        owner.open(seen, False, threading.Event())
    assert refused.value.cause == camera_owner.ABSENT
    assert [name for _, name, _ in pc.opens] == ["wrist"] and pc.open == {}, "it was opened, and closed unread"
    assert owner.why_not(link) == camera_owner.ABSENT, "and one that is gone when Windows is asked is not in use"


def test_a_cable_that_comes_and_goes_at_every_open_is_a_broken_cable():
    """Its bouncing changes the positions of all the others each time."""
    camera, loose = fake_pc.Camera("tower"), fake_pc.Camera("wrist", fake_pc.WRIST_KIND)
    pc = fake_pc.PC(camera, loose)
    owner = camera_owner.Cameras(pc.open_source, pc.plugged, pc.why_not, lambda: False)
    pc.while_opening = lambda: (pc.pull(loose), pc.plug(loose, 2))
    with pytest.raises(camera_owner.Unavailable) as refused:
        owner.open(pc.plugged()[0], False, threading.Event())
    assert refused.value.cause == camera_owner.UNSTEADY and len(pc.opens) == camera_owner.LOOKS and pc.open == {}


@pytest.mark.parametrize("profile", ["legacy", "tower_v1"])
def test_two_that_were_swapped_send_nothing_from_that_moment_on(profile):
    """Acceptance 4b's second half, through the bridge: not one picture of the wrong camera, and both roles say it."""
    one, two = fake_pc.Camera("one"), fake_pc.Camera("two")
    with Running(one, two, profile=profile, scene=one, gripper=two) as running:
        running.ingest.wait_for(1, 5), running.ingest.wait_for(0, 5)
        with running.pc._lock:                   # quicker than any look
            running.pc.pull(one), running.pc.pull(two), running.pc.plug(one, 2), running.pc.plug(two, 1)
        for role in ("scene", "gripper"):
            state = running.wait_for_state(role, state=roles.UNSURE)
            assert "neu zuordnen" in state["message"]
        time.sleep(1.0)
        ours = {0: {fake_pc.picture("two")}, 1: {fake_pc.picture("one")}, 16: {fake_pc.picture("one", 1920, 1080)}}
        if profile == "tower_v1":
            ours[1] = {picture.encoded(scene_split.outside_from_jpeg(*ours[16]), bridge_module.CAPTURE_JPEG_QUALITY)}
        assert all({frame.jpeg for frame in running.ingest.of(cam_id)} <= allowed for cam_id, allowed in ours.items())
        assert sorted(change.role for change in running.changes) == ["gripper", "scene"]


@pytest.mark.parametrize("why, state", [({"refuses": 0x80070020}, camera_owner.IN_USE),
                                        ({"refuses": mf_devices.E_ACCESSDENIED}, camera_owner.PRIVACY)])
@pytest.mark.parametrize("profile", ["legacy", "tower_v1"])
def test_a_camera_that_does_not_open_says_why_and_is_tried_again(profile, why, state):
    camera = fake_pc.Camera("tower", **why)
    with Running(camera, profile=profile, scene=camera) as running:
        said = running.wait_for_state("scene", state=state)
        assert said["message"] == bridge_module.SENTENCES_DE[state].format(
            role="Szenen-Kamera" if profile == "legacy" else "Turm-Kamera")
        camera.refuses = 0
        running.ingest.wait_for(1)
        running.wait_for_state("scene", state="streaming", message="")


def test_a_camera_that_was_never_there_is_opened_as_soon_as_it_comes():
    camera = fake_pc.Camera("tower")
    running = Running(camera, profile="tower_v1", scene=camera)
    running.pc.pull(camera)
    with running:
        said = running.wait_for_state("scene", state=roles.ABSENT)
        assert "nicht angeschlossen" in said["message"]
        running.pc.plug(camera, 1)
        running.ingest.wait_for(1)


def test_a_tower_that_is_plugged_in_anew_is_not_made_to_wait(monkeypatch):
    """What a student does with a camera that did not work: out and in again. The back-off that had grown is over then."""
    monkeypatch.setattr(scene_split, "RETRY_FIRST_S", scene_split.RETRY_MAX_S)
    camera = fake_pc.Camera("tower", refuses=0x80070020)
    with Running(camera, profile="tower_v1", scene=camera) as running:
        running.wait_for_state("scene", state=camera_owner.IN_USE)
        running.pc.pull(camera)
        running.wait_for_state("scene", state=roles.LOST)
        camera.refuses = 0
        running.pc.plug(camera, 1)
        begun = time.monotonic()
        running.ingest.wait_for(1)
        assert time.monotonic() - begun < scene_split.RETRY_MAX_S / 2


def test_a_loose_cable_does_not_fill_the_protokoll():
    """It comes and goes for a whole lesson. Each thing is said again only after half a minute."""
    said: list = []

    class Table:
        _say = staticmethod(said.append)
    seat = type("Seat", (), {"role": "scene", "name_de": "Szenen-Kamera", "state": "x", "camera": None})()
    told, when = {}, {}
    for second in range(120):
        bridge_module.Bridge._note(Table, seat, {"message": "weg" if second % 4 < 2 else "", "state": "x"}, told, when, float(second))
    assert 6 <= len(said) <= 10 and said[0] == "[WARNUNG] weg", said


# ── the light ────────────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("profile", ["legacy", "tower_v1"])
def test_too_dark(profile):
    """Acceptance 8."""
    camera = fake_pc.Camera("tower", fps=30.0, luma=10)
    sentence = texts_de.CAPTURE_TOO_DARK_DE.format(role="Szenen-Kamera" if profile == "legacy" else "Turm-Kamera")
    with Running(camera, profile=profile, scene=camera) as running:
        running.ingest.wait_for(1)
        begun = time.monotonic()
        assert running.wait_for_state("scene", dark=True)["message"] == sentence
        assert time.monotonic() - begun > 2.0, "a hand in front of the lens is no darkness"
        time.sleep(2.0)
        assert [line for line in running.said if sentence in line] == ["[WARNUNG] " + sentence]
        camera.luma = 120
        assert running.wait_for_state("scene", dark=False)["message"] == ""


@pytest.mark.parametrize("looks, dark", [([20, 20, 20], False), ([20] * 4, True), ([20, 20, 20, 90, 20, 20, 20], False),
                                         ([20] * 4 + [90, 90, 90, 20, 90, 90, 90], True), ([20] * 4 + [90] * 4, False),
                                         ([20] * 4 + [None] * 9, True), ([bridge_module.DARK_LUMA] * 9, False)])
def test_the_light_is_judged_by_three_seconds_in_a_row(looks, dark):
    light = bridge_module.Light()
    for now, brightness in enumerate(looks):
        light.look(brightness, float(now))
    assert light.dark is dark


# ── the tower ────────────────────────────────────────────────────────────────────────────────────────────────

def test_the_tower_s_three_pictures_come_from_one(tmp_path):
    """Ids 1, 16 and 17: the outside picture derived at this process's quality, the studio picture the camera's own bytes, the
    state with the derivation's name (acceptance 11 as C5-00 changed it)."""
    import json

    camera = fake_pc.Camera("tower", fps=30.0)
    with Running(camera, profile="tower_v1", scene=camera) as running:
        outside = running.ingest.wait_for(1)[-1]
        studio = running.ingest.wait_for(16)[-1]
        state = json.loads(running.ingest.wait_for(17)[-1].jpeg)
    assert studio.jpeg == fake_pc.picture("tower", 1920, 1080)
    assert picture.is_whole(outside.jpeg, (640, 480))
    derived = scene_split.outside_from_jpeg(studio.jpeg)
    assert outside.jpeg == picture.encoded(derived, bridge_module.CAPTURE_JPEG_QUALITY)
    assert state["profile_id"] == scene_split.profile_id(95) and state["state"] == "streaming", state


def test_a_bad_picture_of_the_tower_is_not_the_studio_s_either():
    good, bad = fake_pc.picture("tower", 1920, 1080), cut(fake_pc.picture("tower", 1920, 1080))
    camera = fake_pc.Camera("tower", fps=30.0, frames=[good] * 40 + [bad, good, bad, good])
    with Running(camera, profile="tower_v1", scene=camera) as running:
        running.ingest.wait_for(16, 5)
        wait_until(lambda: running.states and running.states[-1][1]["scene"]["dropped"] >= 2)
    assert {frame.jpeg for frame in running.ingest.of(16)} == {good}


# ── what goes wrong inside ───────────────────────────────────────────────────────────────────────────────────

def test_a_tower_whose_pictures_would_be_wrong_stays_off_and_says_so(monkeypatch):
    """The self-test of the derivation failed: no picture at all is better than a shifted one."""
    monkeypatch.setattr(scene_split, "selftest", lambda: "the window moved")
    camera = fake_pc.Camera("tower")
    with Running(camera, profile="tower_v1", scene=camera) as running:
        said = running.wait_for_state("scene", state=scene_split.FAULT_SELFTEST)
        assert said["message"] == camera_bridge.SCENE_SELFTEST_FAILED_DE
        assert running.pc.opens == [] and running.ingest.of(1) == []


def test_a_fault_in_one_picture_costs_that_picture(monkeypatch):
    camera = fake_pc.Camera("wrist", size=(1280, 720), fps=60.0)
    recorded, calls = picture.recorded, []

    def fails_twice(*given):
        calls.append(1)
        if len(calls) in (3, 4):
            raise cv2.error("no memory")
        return recorded(*given)
    monkeypatch.setattr(picture, "recorded", fails_twice)
    with Running(camera, gripper=camera) as running:
        running.ingest.wait_for(0, 10)
        assert running.wait_for_state("gripper", state="streaming")["dropped"] >= 2


def test_a_listener_that_does_not_know_the_preamble_gets_nothing():
    """The tier died, and another account's program has its port: it hears 32 random bytes, again and again."""
    from edubotics_proc import net

    listener, heard, over = net.listen_exclusive(), [], threading.Event()
    listener.settimeout(0.1)

    def stranger() -> None:
        while not over.is_set():
            with contextlib.suppress(TimeoutError):
                connection, _ = listener.accept()
                with connection:
                    connection.settimeout(1.0)
                    got = b""
                    with contextlib.suppress(OSError):
                        got = connection.recv(65536)
                        connection.sendall(b"\0" * 64)               # as if it had proved something
                        while more := connection.recv(65536):
                            got += more
                    heard.append(got)
    listens = threading.Thread(target=stranger, daemon=True)
    listens.start()
    camera = fake_pc.Camera("wrist")

    class Stranger:
        port = listener.getsockname()[1]
        close = staticmethod(lambda: (over.set(), listens.join(10), listener.close()))
    with Running(camera, ingest=Stranger, gripper=camera) as running:
        wait_until(lambda: len(heard) >= 3)
        wait_until(lambda: running.states and running.states[-1][1]["gripper"]["state"] == "streaming")
    assert all(len(got) == 32 for got in heard) and len(set(heard)) == len(heard)
