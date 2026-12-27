# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Who has the cameras: previews, the tower's probe, the roles, the next robot tier (spec C, C4-10 (b), (c), acceptance 4;
C4-10b (a)).

The product's capture process on its real pipes, with the cameras of a simulated PC (``tools/capture_rig.py``), first with
the test as its station, then under the product's own station and page.
"""

from __future__ import annotations

from pathlib import Path
import socket
import sys
import time
from urllib.parse import quote

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import capture_rig  # noqa: E402
from capture_rig import PREAMBLE, CaptureProcess, Ingest, wait_until  # noqa: E402
import fake_pc  # noqa: E402
import family  # noqa: E402
from edubotics_capture import __main__ as program  # noqa: E402  (fake_pc put native/capture on the path)
from edubotics_capture import cameras as camera_owner  # noqa: E402
from edubotics_capture import mf_devices, picture, roles, texts_de  # noqa: E402
from edubotics_capture.today import camera_bridge  # noqa: E402
from edubotics_station import kit_state, supervisor  # noqa: E402
from edubotics_station import texts_de as station_texts  # noqa: E402
from hostile import entry  # noqa: E402
import reads  # noqa: E402
from station_rig import Place, Rig  # noqa: E402
from test_system_api_contract import Station, disk  # noqa: E402,F401

pytestmark = pytest.mark.stack
TOWER, WRIST = {"name": "tower"}, {"name": "wrist", "kind": fake_pc.WRIST_KIND}


def scanned(capture: CaptureProcess) -> dict:
    """``{name of the camera: what the page would get of it}``, in the order of the sockets."""
    before = len(capture.of("scan_result"))
    capture.control.send("scan")
    found = capture.wait_for("scan_result", before + 1)[-1]["cameras"]
    return {"wrist" if "720P" in camera["name"] else "tower" if not before and number == 0 else f"camera {number}": camera
            for number, camera in enumerate(found)}


def bridge(capture: CaptureProcess, ingest: Ingest, profile: str = "legacy", preamble: str = PREAMBLE, **roles) -> None:
    capture.control.send("bridge_start", ingest_port=ingest.port, preamble=preamble, profile=profile, used=list(roles),
                         roles=[{**camera, "role": role} for role, camera in roles.items()])


def where(camera: dict) -> dict:
    return {"device": camera["path"], "arrived": camera["arrived"]}


def show(capture: CaptureProcess, number: int, camera: dict) -> None:
    capture.control.send("preview_start", number=number, device=camera["path"], arrived=camera["arrived"])


# ── the process ──────────────────────────────────────────────────────────────────────────────────────────────

def test_a_scan_opens_no_camera(tmp_path):
    """Acceptance (b): a picture of every camera was taken for the list, with whoever sits in front of them in it."""
    with CaptureProcess(tmp_path, [TOWER, WRIST]) as capture:
        assert [camera["name"] for camera in scanned(capture).values()] == [
            "Innomaker-U20CAM-1080P (USB-Anschluss 1, Hub 1)", "Innomaker-U20CAM-720P (USB-Anschluss 2, Hub 1)"]
        capture.stage.do("pull", "tower")
        assert len(scanned(capture)) == 1 and capture.stage.seen("opens") == []


def test_the_previews_stop_before_the_bridge_claims_a_device(tmp_path):
    """Two previews of the very cameras a lesson needs, whose reads take half a second: the bridge gets each camera once its
    preview has given it back, and no camera is ever open twice."""
    slow = {"fps": 2.0}
    with CaptureProcess(tmp_path, [{**TOWER, **slow}, {**WRIST, **slow}]) as capture, Ingest() as ingest:
        cameras = scanned(capture)
        for number, name in enumerate(("tower", "wrist"), 1):
            show(capture, number, cameras[name])
        wait_until(lambda: {1, 2} <= {number for number, _ in capture.shown})
        bridge(capture, ingest, scene=cameras["tower"], gripper=cameras["wrist"])
        assert ingest.wait_for(1)[0].jpeg == fake_pc.picture("tower") and ingest.wait_for(0)[0].jpeg == fake_pc.picture("wrist")
        assert {said["number"] for said in capture.wait_for("preview_end", 2)} == {1, 2}
        assert "Vorschau wurde beendet" not in capture.log.decode(), "nobody has to be told"
        assert capture.stage.seen("opened_twice") == [] and len(capture.stage.seen("opens")) == 4
        shown = len(capture.shown)
        show(capture, 3, cameras["tower"])
        assert capture.wait_for("preview_end", 3)[-1]["number"] == 3, "the lesson keeps its cameras"
        assert len(capture.shown) == shown and len(capture.stage.seen("opens")) == 4


def test_a_preview_shows_what_a_role_would_record_and_its_number_says_whose_it_is(tmp_path):
    wide = {"name": "wide", "size": [1280, 720], "fourcc": "YUY2"}
    with CaptureProcess(tmp_path, [TOWER, wide]) as capture:
        cameras = list(scanned(capture).values())
        for number, camera in enumerate(cameras, 1):
            show(capture, number, camera)
        wait_until(lambda: len([1 for number, _ in capture.shown if number == 2]) > 20)
        by_number = {number: jpeg for number, jpeg in list(capture.shown)}
        assert by_number[1] == fake_pc.picture("tower")
        assert picture.is_whole(by_number[2], picture.SIZE) and by_number[2] != by_number[1]
        begun, before = time.monotonic(), len(capture.shown)
        time.sleep(2.0)
        rate = (len(capture.shown) - before) / (time.monotonic() - begun) / 2
        assert 7 < rate < 18, "15 a second, of a camera that gives 200"
        capture.control.send("preview_stop", number=1)
        assert capture.wait_for("preview_end")[0]["number"] == 1
        time.sleep(0.2)
        begun = len(capture.shown)
        wait_until(lambda: len(capture.shown) > begun + 5)
        assert {number for number, _ in capture.shown[begun:]} == {2}, "the other one goes on"


def test_a_preview_whose_camera_is_pulled_ends_with_a_black_picture_and_a_reason(tmp_path):
    """A browser shows the last picture of a stream that ended for as long as the page stands there."""
    with CaptureProcess(tmp_path, [TOWER]) as capture:
        camera = scanned(capture)["tower"]
        show(capture, 1, camera)
        wait_until(lambda: capture.shown)
        capture.stage.do("pull", "tower")
        capture.wait_for("preview_end")
        assert picture.brightness(picture.Picture(capture.shown[-1][1])) < 5, "before its end is said"
        capture.wait_for_line(texts_de.PREVIEW_ENDED_DE.format(why=texts_de.PREVIEW_SILENT_DE))
        shown = len(capture.shown)
        show(capture, 2, camera)
        capture.wait_for("preview_end", 2)
        assert len(capture.shown) == shown, "one that never began shows nothing, not even black"
        capture.wait_for_line("Die Kamera ist nicht angeschlossen.")


@pytest.mark.parametrize("refuses, says", [(mf_devices.E_ACCESSDENIED, "Datenschutz"), (0x80070020, "Teams")])
def test_a_camera_windows_keeps_back_is_said_with_its_reason(tmp_path, refuses, says):
    with CaptureProcess(tmp_path, [{**TOWER, "refuses": refuses}]) as capture:
        show(capture, 1, scanned(capture)["tower"])
        capture.wait_for("preview_end")
        capture.wait_for_line(says)
        assert capture.shown == []


def test_the_probe_borrows_the_previews_cameras_and_gives_them_back(tmp_path):
    with CaptureProcess(tmp_path, [{**TOWER, "fps": 30.0}], SIGN_S=0.2) as capture:
        camera = scanned(capture)["tower"]
        show(capture, 1, camera)
        wait_until(lambda: capture.shown)
        capture.control.send("probe", **where(camera))
        (result,) = capture.wait_for("probe_result")
        assert (result["reason_de"], result["stopped"]) == ("", False) and "1920×1080" in result["log_de"], result
        assert capture.of("working"), "the station waits for a sign of life, not for the end"
        shown = len(capture.shown)
        wait_until(lambda: len(capture.shown) > shown + 3)
        assert capture.of("preview_end") == [] and capture.stage.seen("opened_twice") == []
        assert [tower for _, _, tower in capture.stage.seen("opens")] == [False, True, False]


def test_a_preview_of_the_camera_that_is_being_probed_waits_for_it(tmp_path):
    """The student clicks „Ansehen“ while the box is judged. It ended with „antwortet nicht mehr“ and an order to pull the cable,
    for a camera that worked: whoever has it is waited for as long as none of its calls hangs."""
    with CaptureProcess(tmp_path, [{**TOWER, "fps": 6.0}], HUNG_S=2) as capture:
        camera = scanned(capture)["tower"]
        capture.control.send("probe", **where(camera))
        wait_until(lambda: capture.stage.seen("open") == ["tower"])
        begun = time.monotonic()
        show(capture, 1, camera)
        capture.wait_for("probe_result")
        assert time.monotonic() - begun > 2.5, "longer than a hang"
        wait_until(lambda: len(capture.shown) > 3)
        assert capture.of("preview_end") == [] and capture.stage.seen("opened_twice") == []


@pytest.mark.parametrize("camera, sentence", [
    ({"silent": True, "read_s": 0.1}, camera_bridge.SCENE_PROBE_NO_FRAMES_DE),
    ({"size": [640, 480], "fps": 30.0}, camera_bridge.SCENE_PROBE_REFUSED_DE)])
def test_the_probe_says_what_release_2_41_says(tmp_path, camera, sentence):
    with CaptureProcess(tmp_path, [{**TOWER, **camera}]) as capture:
        capture.control.send("probe", **where(scanned(capture)["tower"]))
        assert capture.wait_for("probe_result")[0]["reason_de"] == sentence


def test_the_probe_names_the_cause_a_camera_did_not_open_for(tmp_path):
    with CaptureProcess(tmp_path, [TOWER]) as capture:
        capture.control.send("probe", device="nobody's link", arrived=1)
        reason = capture.wait_for("probe_result")[0]["reason_de"]
        assert reason == texts_de.CAPTURE_ABSENT_DE.format(role="Turm-Kamera") + " " + camera_bridge._NOT_ACTIVATED_DE


def test_a_lesson_that_starts_cuts_a_probe_off(tmp_path):
    """The probe of a silent camera takes half a minute, and the arm waits for nobody."""
    with CaptureProcess(tmp_path, [{**TOWER, "silent": True}, WRIST]) as capture, Ingest() as ingest:
        cameras = scanned(capture)
        show(capture, 1, cameras["wrist"])
        wait_until(lambda: capture.shown)
        capture.control.send("probe", **where(cameras["tower"]))
        wait_until(lambda: capture.stage.seen("open") == ["tower"])
        begun = time.monotonic()
        bridge(capture, ingest, gripper=cameras["wrist"])
        (result,) = capture.wait_for("probe_result")
        assert result["stopped"] is True and result["reason_de"] == texts_de.PROBE_STOPPED_DE
        ingest.wait_for(0)
        assert time.monotonic() - begun < 5.0
        assert capture.wait_for("preview_end")[0]["number"] == 1, "nor does the preview come back beside the lesson"
        capture.control.send("probe", **where(cameras["wrist"]))
        assert capture.wait_for("probe_result", 2)[1]["stopped"] is True and capture.stage.seen("opened_twice") == []


def test_a_camera_that_hangs_never_holds_another_one_up(tmp_path):
    """Its call into the driver does not come back. The lesson has its other camera at once; when the hung one is all there is,
    the process ends, which alone gets it back."""
    with CaptureProcess(tmp_path, [TOWER, WRIST], HUNG_S=2) as capture, Ingest() as ingest:
        cameras = scanned(capture)
        show(capture, 1, cameras["tower"])
        wait_until(lambda: capture.shown)
        capture.stage.do("set", "tower", {"hangs": True})
        time.sleep(0.1)
        begun = time.monotonic()
        bridge(capture, ingest, scene=cameras["tower"], gripper=cameras["wrist"])
        assert ingest.wait_for(0, 5)[4].at - begun < 5.0
        assert "antwortet nicht mehr" in capture.wait_for_state("scene", camera_owner.HUNG)["message"]
        ingest.wait_for(0, 1000)
        assert capture.process.poll() is None and ingest.of(1) == []
        capture.control.send("bridge_stop")
        assert capture.process.wait(30) == program.EXIT_HUNG


@pytest.mark.parametrize("profile", ["legacy", "tower_v1"])
def test_a_pc_that_stands_still_interrupts_no_lesson(tmp_path, profile):
    """All of the process stands, its reader and its timer, as on a PC that has no time for it. The tower was closed after 2 s,
    opened again and proven for some seconds more; and of both cameras what the driver had taken before went on as of now."""
    tower = {**TOWER, "fps": 30.0, "keeps": 5}
    with Ingest() as ingest, CaptureProcess(tmp_path, [tower]) as capture:
        bridge(capture, ingest, profile, scene=scanned(capture)["tower"])
        ingest.wait_for(1, 30)
        first = {cam_id: len(ingest.of(cam_id)) for cam_id in (1, 16)}       # what made those had OpenCV to load first
        for still_s in (2.2, 4.0, 9.0):
            with family.standing_still(capture.process.pid):
                time.sleep(still_s)
            ingest.wait_for(1, len(ingest.of(1)) + 30)
        assert capture.log.count(b"open after") == 1, capture.log.decode()
        said = {one["state"] for event in capture.of("state") for one in event["cameras"]}
        assert said <= {"opening", "streaming", "silent"}, "„silent“ for a second at most: after 5 s the page may ask before the reader is back"
        assert {picture.brightness(picture.Picture(frame.jpeg, None)) > 2 * fake_pc.OLD_LUMA
                for cam_id in first for frame in ingest.of(cam_id)[first[cam_id]:]} == {True}, "one from before a standstill"


def test_a_tower_that_opens_slowly_is_waited_for_beside_a_camera_that_hangs(tmp_path):
    """The process itself, with its two looks a second apart: it ended when the tower was open and its first pictures were being
    looked at. The next one opened it as slowly, beside the same sick camera, and so on until the lesson was over."""
    with CaptureProcess(tmp_path, [{**TOWER, "open_s": 7.0, "first_s": 1.5, "fps": 10.0}, WRIST], HUNG_S=3) as capture, Ingest() as ingest:
        cameras = scanned(capture)
        bridge(capture, ingest, "tower_v1", scene=cameras["tower"], gripper=cameras["wrist"])
        ingest.wait_for(0)
        capture.stage.do("set", "wrist", {"hangs": True})
        capture.wait_for_state("gripper", camera_owner.HUNG)
        assert not ingest.of(1) and capture.process.poll() is None
        ingest.wait_for(1, 10)
        time.sleep(2.5)                                      # two more looks
        assert capture.process.poll() is None, capture.log[-600:].decode()


def test_the_probe_of_a_camera_that_hangs_says_so(tmp_path):
    with CaptureProcess(tmp_path, [TOWER, WRIST], HUNG_S=2) as capture:
        camera = scanned(capture)["tower"]
        show(capture, 1, camera)
        wait_until(lambda: capture.shown)
        capture.stage.do("set", "tower", {"hangs": True})
        capture.control.send("probe", **where(camera))
        assert capture.wait_for("probe_result")[0]["reason_de"].startswith("Die Turm-Kamera antwortet nicht mehr.")


def test_a_camera_that_is_only_slow_is_no_reason_to_end(tmp_path):
    """Media Foundation's read of a silent camera takes ten seconds; three of them are not one that hangs."""
    with CaptureProcess(tmp_path, [{**TOWER, "silent": True, "read_s": 1.5}], HUNG_S=3, _FIRST_FRAME_REOPEN_S=4.0) as capture:
        show(capture, 1, scanned(capture)["tower"])
        capture.wait_for("preview_end")
        capture.wait_for_line(texts_de.PREVIEW_SILENT_DE)
        assert capture.process.poll() is None


def test_the_end_does_not_wait_for_a_camera_that_hangs(tmp_path):
    with CaptureProcess(tmp_path, [TOWER]) as capture:
        show(capture, 1, scanned(capture)["tower"])
        wait_until(lambda: capture.shown)
        capture.stage.do("set", "tower", {"hangs": True})
        begun = time.monotonic()
        capture.control.send("shutdown")
        assert capture.process.wait(30) == 0 and time.monotonic() - begun < supervisor.CAPTURE_END_S


def test_a_station_that_is_gone_ends_it_while_pictures_flow(tmp_path):
    """Nobody reads the pictures any more: the pipe is full, and its writer may not hold the end up."""
    with CaptureProcess(tmp_path, [TOWER]) as capture, Ingest() as ingest:
        bridge(capture, ingest, scene=scanned(capture)["tower"])
        ingest.wait_for(1, 10)
        capture.control.close()
        assert capture.process.wait(supervisor.CAPTURE_END_S) == 0


def test_a_process_that_can_open_no_camera_lives_and_says_so(tmp_path):
    """The station would only start it again."""
    verdict = ("media_feature_pack", texts_de.CAPTURE_NO_MEDIA_DE)
    with CaptureProcess(tmp_path, [TOWER], verdict) as capture, Ingest() as ingest:
        state = capture.of("state")[0]
        assert (state["ok"], state["code"], state["message"]) == (False, *verdict)
        assert scanned(capture) == {}
        capture.control.send("probe", device="x", arrived=1)
        assert capture.wait_for("probe_result")[0]["reason_de"] == texts_de.CAPTURE_NO_MEDIA_DE
        capture.control.send("preview_start", number=1, device="x", arrived=1)
        capture.wait_for("preview_end")
        bridge(capture, ingest, scene={"path": "x", "name": "x", "arrived": 1, "sure": "alone"})
        capture.control.send("scan")
        capture.wait_for("scan_result", 2)
        assert capture.stage.seen("opens") == [] and ingest.connections == [] and capture.process.poll() is None


@pytest.mark.parametrize("event", [
    {"event": "bridge_start", "ingest_port": 0, "preamble": PREAMBLE, "roles": [], "used": [], "profile": "legacy"},
    {"event": "bridge_start", "ingest_port": "5000", "preamble": PREAMBLE, "roles": [], "used": [], "profile": "legacy"},
    {"event": "bridge_start", "ingest_port": 5000, "preamble": PREAMBLE, "roles": [{"role": "scene"}], "used": ["scene"], "profile": "legacy"},
    {"event": "preview_start"}, {"event": "nobody knows"}, {"event": ["scan"]}])
def test_an_event_that_makes_no_sense_costs_itself_alone(tmp_path, event):
    """Port 0 would have been today's fixed 9091, where any account of the PC may listen."""
    with CaptureProcess(tmp_path, [TOWER]) as capture:
        capture.control.send(**event)
        assert "tower" in scanned(capture)
        capture.wait_for_line("failed (")
        assert PREAMBLE not in capture.log.decode()
        assert capture.stage.seen("opens") == []


# ── under the station ────────────────────────────────────────────────────────────────────────────────────────

class Tier:
    """The ingest of the stand-in robot tiers: one port, and the preamble of the tier that lives."""

    def __init__(self, rig) -> None:
        self._rig = rig
        self.ingest = Ingest(lambda: self._rig.stage.journal("robot", "ready")[-1]["preamble"])


def with_cameras(tmp_path: Path, *cameras, **values) -> capture_rig.Adapter:
    return capture_rig.Adapter(capture_rig.Stage(tmp_path / "pc", list(cameras), **values))


def preview(station: Station, path: str):
    """The connection of a page's ``<img>``, after its request."""
    client = socket.create_connection(("127.0.0.1", station.front.port), timeout=30)
    client.sendall(station.front.head(f"/api/system/cameras/preview?device={quote(path, safe='')}", origin="ours"))
    return client


def parts(client, count: int) -> list:
    """The first ``count`` pictures, as a browser cuts them out of the stream; what precedes them is the head."""
    got = reads.until(lambda: client.recv(65536), lambda got: got.count(b"--picture\r\n") > count)
    head, *these = got.split(b"--picture\r\n")
    assert b"200 OK" in head and b"multipart/x-mixed-replace" in head and b"no-store" in head
    return [part.partition(b"\r\n\r\n")[2][:-2] for part in these[:count]]


def camera_named(station: Station, name: str) -> dict:
    return next(camera for camera in station.ask("GET", "/cameras/scan")[1]["cameras"] if name in camera["name"])


def test_the_page_sees_a_camera_and_leaves_it_by_closing_the_connection(tmp_path):
    """The whole way: camera, process, pipe, station, browser. Nobody says „stop“ for a page that is closed."""
    adapter = with_cameras(tmp_path, TOWER, WRIST)
    with Station(tmp_path, capture_process=adapter) as station:
        path = camera_named(station, "1080P")["path"]
        with preview(station, path) as client, preview(station, path) as other:
            assert parts(client, 3) == parts(other, 3) == [fake_pc.picture("tower")] * 3
            assert len(adapter.stage.seen("opens")) == 1, "two pages share one camera"
        wait_until(lambda: adapter.stage.seen("open") == [])


def test_a_start_ends_the_page_s_preview_and_refuses_another_one(tmp_path):
    adapter = with_cameras(tmp_path, TOWER)
    with Station(tmp_path, capture_process=adapter) as station:
        camera = camera_named(station, "1080P")
        assert station.ask("POST", "/cameras/roles", {"cameras": [{**camera, "role": "scene"}]})[0] == 200
        with preview(station, camera["path"]) as client, Tier(station).ingest as ingest:
            parts(client, 1)
            station.stage.order(robot={"ingest_port": ingest.port})
            assert station.ask("POST", "/environment/start", {})[0] == 200
            assert ingest.wait_for(1)[0].jpeg == fake_pc.picture("tower")
            reads.until(lambda: client.recv(65536), lambda got: got.endswith(b"0\r\n\r\n"))        # the end of an answer in chunks
            refused = station.ask("GET", "/cameras/preview?device=" + quote(camera["path"], safe=""))
            assert refused == (409, {"ok": False, "message": station_texts.STOP_FIRST_DE})
            assert adapter.stage.seen("opened_twice") == []


def test_no_picture_is_an_answer_and_no_empty_stream(tmp_path):
    adapter = with_cameras(tmp_path, {**TOWER, "refuses": mf_devices.E_ACCESSDENIED})
    with Station(tmp_path, capture_process=adapter) as station:
        with preview(station, camera_named(station, "1080P")["path"]) as client:
            assert client.recv(4096).startswith(b"HTTP/1.1 503 ")


def test_capture_follows_a_respawned_robot_tier(tmp_path):
    """Acceptance (c), the real process: when the tier dies its port is anybody's. The pictures stop, and go to the next
    tier with that one's preamble."""
    adapter = with_cameras(tmp_path, TOWER)
    place, tower = Place(), fake_pc.Camera("tower")
    place.kit = {**place.kit, "roles": fake_pc.entries(roles.Roles(), fake_pc.PC(tower), scene=tower)}
    with Rig(tmp_path, place=place, capture_process=adapter) as rig, Tier(rig).ingest as ingest:
        rig.stage.order(robot={"ingest_port": ingest.port})
        rig.up()
        ingest.wait_for(1, 20)
        rig.kill("robot")
        rig.stage.wait_for("robot", "ready", 2)
        wait_until(lambda: len(ingest.connections) == 2)
        wait_until(lambda: [frame for frame in ingest.frames if frame.connection == 1])
        assert len({entry["preamble"] for entry in rig.stage.journal("robot", "ready")}) == 2
        assert adapter.stage.seen("opened_twice") == []


def test_a_capture_process_that_dies_costs_a_gap_and_nothing_else(tmp_path):
    """Acceptance 6. The next one is told of the lesson that runs; for the recorder a source was silent for some seconds and
    goes on in the same time: its stamps are later than every one before."""
    adapter = with_cameras(tmp_path, TOWER)
    with Station(tmp_path, capture_process=adapter) as station, Tier(station).ingest as ingest:
        camera = camera_named(station, "1080P")
        station.ask("POST", "/cameras/roles", {"cameras": [{**camera, "role": "scene"}]})
        station.stage.order(robot={"ingest_port": ingest.port})
        station.ask("POST", "/environment/start", {})
        ingest.wait_for(1, 20)
        station.kill("capture")
        wait_until(lambda: [frame for frame in ingest.of(1) if frame.connection == 1])
        before, after = ([frame for frame in ingest.of(1) if frame.connection == number] for number in (0, 1))
        assert max(frame.capture_ns for frame in before) < min(frame.capture_ns for frame in after)
        gap = after[0].at - before[-1].at
        skew = (after[0].capture_ns - before[-1].capture_ns) / 1e9 - gap
        assert supervisor.RESPAWN_S < gap < supervisor.RESPAWN_S + 5 and abs(skew) < 0.05
        assert station.supervisor.phase == supervisor.UP and len(station.stage.journal("robot", "starts")) == 1


def entry_of(station: Station, role: str) -> dict:
    return next(camera for camera in station.kit.read().camera_roles if camera["role"] == role)


def give(station: Station, **cameras: dict) -> tuple:
    return station.ask("POST", "/cameras/roles", {"cameras": [{**camera, "role": role} for role, camera in cameras.items()]})


def next_capture_process(station: Station) -> None:
    dead = station.supervisor._children[supervisor.CAPTURE]
    station.kill("capture")
    wait_until(lambda: station.supervisor._children.get(supervisor.CAPTURE, dead) is not dead)


def test_a_camera_in_another_socket_is_in_the_kit_and_in_the_next_bridge(tmp_path):
    """Acceptance 4b, to the file: the page, the next start, and a capture process that is started anew in the middle of the
    lesson, have the camera where it is now."""
    adapter = with_cameras(tmp_path, TOWER, WRIST)
    with Station(tmp_path, capture_process=adapter) as station, Tier(station).ingest as ingest:
        station.kit.change(wrist_camera=True)
        assert give(station, scene=camera_named(station, "1080P"), gripper=camera_named(station, "720P"))[0] == 200
        station.stage.order(robot={"ingest_port": ingest.port})
        assert station.ask("POST", "/environment/start", {})[0] == 200
        ingest.wait_for(1), ingest.wait_for(0)
        adapter.stage.do("pull", "tower")
        time.sleep(1.5)                                      # two looks
        adapter.stage.do("plug", "tower", 4)
        wait_until(lambda: "0004" in entry_of(station, "scene")["path"])
        shown = {camera["role"]: camera["name"] for camera in station.ask("GET", "/status")[1]["cameras"]}
        assert shown["scene"] == "Innomaker-U20CAM-1080P (USB-Anschluss 4, Hub 1)"
        seen = len(ingest.of(1))
        ingest.wait_for(1, seen + 5)
        wait_until(lambda: any(texts_de.CAPTURE_REBOUND_DE.format(role="Szenen-Kamera") in line for line in station.log()))
        next_capture_process(station)
        connections = len(ingest.connections)
        wait_until(lambda: [frame for frame in ingest.of(1) if frame.connection >= connections])
        assert {frame.jpeg for frame in ingest.of(1)} == {fake_pc.picture("tower")}
        assert {frame.jpeg for frame in ingest.of(0)} == {fake_pc.picture("wrist")}


def test_two_that_were_swapped_are_nobody_s_until_the_student_says_so(tmp_path):
    """In the lesson, for the capture process after this one, after the lesson, for the next start and for the next app. Then the
    student assigns, under links the kit had before, and that counts."""
    adapter = with_cameras(tmp_path, TOWER, {"name": "second"})
    with Station(tmp_path, capture_process=adapter) as station, Tier(station).ingest as ingest:
        one, two = station.ask("GET", "/cameras/scan")[1]["cameras"]
        station.kit.change(wrist_camera=True)
        status, answer = give(station, scene=one, gripper=two)
        assert status == 200 and answer["message"].endswith(station_texts.CAMERAS_ALIKE_DE), "said where they are assigned"
        station.stage.order(robot={"ingest_port": ingest.port})
        assert station.ask("POST", "/environment/start", {}) == (200, {"ok": True, "message": station_texts.STARTED_DE})
        ingest.wait_for(1), ingest.wait_for(0)
        for name in ("tower", "second"):
            adapter.stage.do("pull", name)
        adapter.stage.do("plug", "tower", 2)
        adapter.stage.do("plug", "second", 1)
        wait_until(lambda: entry_of(station, "scene")["sure"] == entry_of(station, "gripper")["sure"] == roles.NOBODY)

        def capture() -> dict:
            return station.ask("GET", "/status")[1]["capture"]
        said = wait_until(lambda: None if (now := capture())["ok"] else now)
        assert said["code"] == roles.UNSURE and said["message"] == texts_de.CAPTURE_REASSIGN_DE.format(role="Szenen-Kamera")
        assert station.ask("GET", "/status")[1]["cameras"] == [], "nor does the page show a camera for a role that has none"
        assert give(station, scene=one, gripper=two) == (409, {"ok": False, "message": station_texts.STOP_FIRST_DE})
        ingest.frames.clear()
        next_capture_process(station)
        assert station.ask("GET", "/cameras/scan")[0] == 200, "the next process lives, and was told of the lesson"
        time.sleep(2.0)
        assert ingest.frames == [] and adapter.stage.seen("opens") == [], "it does not believe the old links"
        station.ask("POST", "/environment/stop", {})
        choose = texts_de.CAPTURE_CHOOSE_DE.format(role="Szenen-Kamera")
        wait_until(lambda: capture() == {"ok": False, "code": roles.UNSURE, "message": choose})
        status, answer = station.ask("POST", "/environment/start", {})
        assert status == 200 and answer["message"].startswith(station_texts.STARTED_DE + " ") and "nicht" in answer["message"]
        station.ask("POST", "/environment/stop", {})
        next_capture_process(station)
        wait_until(lambda: capture()["code"] == roles.UNSURE)
        now = {camera["path"]: camera for camera in station.ask("GET", "/cameras/scan")[1]["cameras"]}
        assert set(now) == {one["path"], two["path"]}
        assert give(station, scene=two, gripper=one) == (409, {"ok": False, "message": station_texts.CAMERAS_CHANGED_DE}), "the list of before"
        assert give(station, scene=now[two["path"]], gripper=now[one["path"]])[0] == 200, "by their pictures: each is under the other's link"
        wait_until(lambda: capture()["ok"])
        assert ingest.frames == []
        station.ask("POST", "/environment/start", {})
        assert ingest.wait_for(1)[0].jpeg == fake_pc.picture("tower") and ingest.wait_for(0)[0].jpeg == fake_pc.picture("second")


def test_two_with_old_times_are_known_to_the_process_that_heard_the_choice_and_to_no_other(tmp_path):
    """A PC whose clock was set after its start: every time is from before. Neither the kit nor the page's list, on which nobody
    chose, tells the next process who is who; the student does."""
    adapter = with_cameras(tmp_path, *({"name": name, "from_before": True} for name in ("tower", "second")))
    with Station(tmp_path, capture_process=adapter) as station, Tier(station).ingest as ingest:
        station.kit.change(wrist_camera=True)
        station.stage.order(robot={"ingest_port": ingest.port})

        def capture() -> dict:
            return station.ask("GET", "/status")[1]["capture"]

        def a_lesson_shows_both() -> None:
            ingest.frames.clear()
            status, answer = station.ask("POST", "/environment/start", {})
            assert (status, answer["message"]) == (200, station_texts.STARTED_DE)
            assert ingest.wait_for(1)[0].jpeg == fake_pc.picture("tower") and ingest.wait_for(0)[0].jpeg == fake_pc.picture("second")
            station.ask("POST", "/environment/stop", {})
        for _ in range(2):
            one, two = station.ask("GET", "/cameras/scan")[1]["cameras"]
            assert give(station, scene=one, gripper=two)[0] == 200
            wait_until(lambda: capture()["ok"])
            time.sleep(1.5)                                  # a look
            assert [entry_of(station, role)["sure"] for role in ("scene", "gripper")] == [roles.TWIN] * 2
            a_lesson_shows_both(), a_lesson_shows_both()
            next_capture_process(station)
            assert len(station.ask("GET", "/cameras/scan")[1]["cameras"]) == 2
            wait_until(lambda: capture()["code"] == roles.UNSURE)
            assert [entry_of(station, role)["sure"] for role in ("scene", "gripper")] == [roles.NOBODY] * 2


def test_a_choice_of_a_camera_that_was_changed_since_the_page_showed_it_is_refused(tmp_path):
    """The student saw one, and another one is under its link by the time they click."""
    adapter = with_cameras(tmp_path, TOWER, {"name": "second"})
    with Station(tmp_path, capture_process=adapter) as station:
        one, two = station.ask("GET", "/cameras/scan")[1]["cameras"]
        for name in ("tower", "second"):
            adapter.stage.do("pull", name)
        adapter.stage.do("plug", "tower", 2)
        adapter.stage.do("plug", "second", 1)
        adapter.stage.seen("opens")                          # both cables are where they are now
        assert give(station, scene=one) == (409, {"ok": False, "message": station_texts.CAMERAS_CHANGED_DE})
        with preview(station, one["path"]) as client:
            assert client.recv(4096).startswith(b"HTTP/1.1 503 "), "nor is the other one's picture shown under its name"
        assert station.kit.read().camera_roles == [] and adapter.stage.seen("opens") == []


@pytest.mark.parametrize("second", [{"name": "second"}, WRIST], ids=["two of one model", "the V1's two"])
def test_a_list_that_is_older_than_the_station_s_is_no_choice(tmp_path, second):
    """Two cameras changed sockets, and another window, or this one, has searched since. What is saved is what somebody saw in
    THEIR list, never what is under its links by now: the scene showed the other one."""
    adapter = with_cameras(tmp_path, TOWER, second)
    with Station(tmp_path, capture_process=adapter) as station, Tier(station).ingest as ingest:
        station.kit.change(wrist_camera=True)
        old = station.ask("GET", "/cameras/scan")[1]["cameras"]
        for name in ("tower", second["name"]):
            adapter.stage.do("pull", name)
        time.sleep(1.5)                                      # a look
        adapter.stage.do("plug", "tower", 2)
        adapter.stage.do("plug", second["name"], 1)
        new = wait_until(lambda: listed if len(listed := station.ask("GET", "/cameras/scan")[1]["cameras"]) == 2 else None)
        one_new = next(camera for camera in new if camera["path"] != old[1]["path"])
        for picked in ({"scene": old[0], "gripper": old[1]}, {"scene": old[0]}, {"scene": one_new, "gripper": old[1]}):
            assert give(station, **picked) == (409, {"ok": False, "message": station_texts.CAMERAS_CHANGED_DE})
        assert station.kit.read().camera_roles == []
        station.ask("GET", "/cameras/scan")                  # another window searches, and nothing has moved: no reason to refuse
        by_socket = {camera["path"].split("&0&")[-1][:4]: camera for camera in new}
        assert give(station, scene=by_socket["0002"], gripper=by_socket["0001"])[0] == 200
        station.stage.order(robot={"ingest_port": ingest.port})
        assert station.ask("POST", "/environment/start", {})[0] == 200
        assert ingest.wait_for(1)[0].jpeg == fake_pc.picture("tower") and ingest.wait_for(0)[0].jpeg == fake_pc.picture(second["name"])


def test_a_lesson_that_begins_while_a_choice_is_looked_at_keeps_its_cameras(tmp_path):
    """The list takes its time; the arm does not wait for it. What the page shows is what is recorded."""
    with Station(tmp_path) as station:
        station.ask("GET", "/cameras/scan")
        assert give(station, scene={"path": "cam-a", "arrived": "11"})[0] == 200
        ask = station.supervisor.ask_capture

        def slowly(event, answered_by, **fields):
            answer = ask(event, answered_by, **fields)
            answer.result(30)
            assert station.supervisor.ask("start").result(30).outcome == supervisor.STARTED
            return answer
        station.supervisor.ask_capture = slowly
        assert give(station, scene={"path": "cam-b", "arrived": "12"}) == (409, {"ok": False, "message": station_texts.STOP_FIRST_DE})
        assert entry_of(station, "scene")["path"] == station.stage.wait_for("capture", "bridge_start")[-1]["roles"][0]["path"] == "cam-a"


def test_a_pc_without_media_foundation_says_so_on_every_route(tmp_path):
    """Acceptance (d), 9: the student and the IT read the cause, and everything but the cameras works."""
    said = (503, {"ok": False, "message": texts_de.CAPTURE_NO_MEDIA_DE})
    adapter = capture_rig.Adapter(capture_rig.Stage(tmp_path / "pc", [TOWER], ("media_feature_pack", texts_de.CAPTURE_NO_MEDIA_DE)))
    with Station(tmp_path, capture_process=adapter) as station:
        assert station.ask("GET", "/cameras/scan") == said
        assert station.ask("GET", "/status")[1]["capture"] == {
            "ok": False, "code": "media_feature_pack", "message": texts_de.CAPTURE_NO_MEDIA_DE}
        station.front.front.system_api._cameras = {"x": kit_state.camera_of("x", "of an earlier scan", 1, "alone")}
        assert station.ask("GET", "/cameras/preview?device=x") == said
        assert station.ask("POST", "/cameras/roles", {"cameras": [{"path": "x", "arrived": "1", "role": "scene"}]}) == said
        station.kit.change(camera_roles=[entry("x", "scene")])
        assert station.ask("POST", "/scene-camera-profile", {"profile": "tower_v1"}) == said
        assert station.ask("POST", "/environment/start", {})[0] == 200


def test_a_probe_that_was_cut_off_judges_nothing(tmp_path):
    with Station(tmp_path, capture={"reason_de": "abgebrochen", "stopped": True}) as station:
        station.ask("GET", "/cameras/scan")
        before = station.kit.change(camera_roles=[entry("cam-a", "scene")], scene_camera_profile="tower_v1")
        assert station.ask("POST", "/cameras/roles", {"cameras": [{"path": "cam-b", "arrived": "12", "role": "scene"}]}) == (
            409, {"ok": False, "message": "abgebrochen", "scene_camera_profile": "tower_v1"})
        assert station.kit.read() == before


def test_a_probe_may_take_longer_than_a_silence(tmp_path, monkeypatch):
    """The supervisor ended a process that gave no answer for 30 s; a probe takes up to 70 s, step by step."""
    monkeypatch.setattr(supervisor, "CAPTURE_ANSWER_S", 1.0)
    with Rig(tmp_path, capture={"works": 15, "works_s": 0.2, "reason_de": ""}) as rig:
        rig.stage.wait_for("capture", "starts")
        begun = time.monotonic()
        assert rig.supervisor.ask_capture("probe", "probe_result", device="x").result(30)["event"] == "probe_result"
        assert time.monotonic() - begun > 2.5 and len(rig.stage.journal("capture", "starts")) == 1


def test_a_kit_without_a_wrist_camera_starts_without_one(tmp_path):
    """The page keeps the choice; nothing is opened for it, and nobody is told that it is missing."""
    with Station(tmp_path) as station:
        station.kit.change(wrist_camera=False, camera_roles=[entry("cam-a", "scene"), entry("cam-b", "gripper")])
        station.ask("POST", "/environment/start", {})
        assert station.stage.wait_for("capture", "bridge_start")[-1]["used"] == ["scene"]
        station.ask("POST", "/environment/stop", {})
        station.kit.change(wrist_camera=True)
        station.ask("POST", "/environment/start", {})
        assert station.stage.wait_for("capture", "bridge_start", 2)[-1]["used"] == ["scene", "gripper"]


def test_a_tier_without_an_ingest_is_no_camera_that_works(tmp_path, monkeypatch):
    """Its start of the ingest failed: the lesson ran, the page said that all is well, and no picture was recorded."""
    begins = supervisor.Supervisor._DOES[supervisor.BRIDGE_START]

    def later(self) -> None:                     # the answer to the click is given before the bridge is told anything
        time.sleep(0.5)
        begins(self)
    monkeypatch.setitem(supervisor.Supervisor._DOES, supervisor.BRIDGE_START, later)
    with Station(tmp_path, robot={"ingest_port": None}) as station:
        assert station.ask("GET", "/status")[1]["capture"]["ok"] is True
        status, answer = station.ask("POST", "/environment/start", {})
        assert (status, answer["message"]) == (200, f"{station_texts.STARTED_DE} {station_texts.TIER_TAKES_NO_PICTURES_DE}")
        assert station.ask("GET", "/status")[1]["capture"] == {
            "ok": False, "code": "no_ingest", "message": station_texts.TIER_TAKES_NO_PICTURES_DE}
        station.ask("POST", "/environment/stop", {})
        assert station.ask("GET", "/status")[1]["capture"]["ok"] is True
