# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The tower camera's probe on the page (spec C, C4-10 (c), acceptance 4; Appendix 2 T3).

What release 2.41's probe says of a camera is what the student reads, word for word: the station and the capture process hold
no copy of a sentence, and a camera is judged by the same function, here for one simulated camera of each kind twice, once
called directly and once through the page, the station and the capture process.
"""

from __future__ import annotations

import ast
from pathlib import Path
import re
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import capture_rig  # noqa: E402
import fake_pc  # noqa: E402
import hostile  # noqa: E402
from edubotics_capture import bridge, mf_devices, ops, opencv, texts_de  # noqa: E402  (fake_pc put native/capture on the path)
from edubotics_capture import cameras as camera_owner  # noqa: E402
from edubotics_capture.today import camera_bridge  # noqa: E402
from edubotics_station import kit_state  # noqa: E402
from edubotics_station import texts_de as station_texts  # noqa: E402
from test_system_api_contract import Station, disk  # noqa: E402,F401

pytestmark = pytest.mark.stack
REPO = Path(__file__).resolve().parents[2]
SENTENCES = {name: value for name, value in vars(camera_bridge).items()
             if re.fullmatch(r"SCENE_PROBE_(?!REPORT)\w+_DE", name)}
CUT = fake_pc.picture("tower", 1920, 1080)[:-500]
CAMERAS = {                                      # what a camera does, and the sentence release 2.41 has for it
    "a webcam without Full HD": ({"size": (640, 480), "fps": 30.0}, "SCENE_PROBE_REFUSED_DE"),
    "one that gives no picture": ({"silent": True, "read_s": 0.2}, "SCENE_PROBE_NO_FRAMES_DE"),
    "one whose pictures arrive cut": ({"frames": [CUT], "fps": 30.0}, "SCENE_PROBE_BROKEN_DE"),
    "one with five pictures a second": ({"fps": 5.0}, "SCENE_PROBE_TOO_SLOW_DE"),
    "one without compression": ({"fps": 5.0, "fourcc": "YUY2"}, "SCENE_PROBE_UNCOMPRESSED_DE")}


def without_rate(text: str) -> str:
    """Two runs of a camera measure 5.0 and 4.9 pictures a second."""
    return re.sub(r"\d+([.,]\d+)?", "#", text)


def test_every_probe_reason_reaches_the_page_unchanged(tmp_path):
    """Each sentence there is, the two with a rate in both forms, over the page's two ways to a probe."""
    reasons = [text.format(rate=rate) for text in SENTENCES.values() for rate in ("", " (nur 12)")]
    reasons.append(f"{camera_bridge.SCENE_OPEN_FAILED_DE} {camera_bridge._NOT_ACTIVATED_DE}")
    assert len(set(reasons)) >= len(SENTENCES) + 2 >= 8
    with Station(tmp_path) as station:
        station.ask("GET", "/cameras/scan")
        answers = iter(reasons)
        ask = station.supervisor.ask_capture

        def answered(event, answered_by, **fields):
            answer = ask(event, answered_by, **fields)
            answer.result(30).update(reason_de=reason, log_de="Bericht zu: " + reason)
            return answer
        station.supervisor.ask_capture = answered
        for number, reason in enumerate(answers):
            station.kit.change(camera_roles=[hostile.entry("cam-a", "scene")], scene_camera_profile=kit_state.TOWER)
            path, body = (("/scene-camera-profile", {"profile": "tower_v1"}) if number % 2 else
                          ("/cameras/roles", {"cameras": [{"path": "cam-b", "arrived": "12", "role": "scene"}]}))
            assert station.ask("POST", path, body) == (
                409, {"ok": False, "message": reason, "scene_camera_profile": kit_state.LEGACY})
            assert station.kit.read().scene_camera_profile == kit_state.LEGACY
            assert "[INFO] Bericht zu: " + reason in station.log()


@pytest.mark.parametrize("what", CAMERAS)
def test_a_camera_is_judged_as_release_2_41_judges_it(tmp_path, what):
    how, sentence = CAMERAS[what]
    pc = fake_pc.PC(fake_pc.Camera("tower", **how))
    said: list = []
    directly = camera_bridge.probe_scene_camera(
        0, log=said.append, open_device=lambda index: bridge.AsCapture(pc.open_source(index, True)))
    assert without_rate(directly) == without_rate(SENTENCES[sentence].format(rate=re.search(r" \([^)]*\d[^)]*\)|$", directly)[0]))
    for_the_process = {name: value for name, value in how.items() if name != "frames"} | (
        {"cuts": True} if "frames" in how else {})
    adapter = capture_rig.Adapter(capture_rig.Stage(tmp_path / "pc", [{"name": "tower", **for_the_process}]))
    with Station(tmp_path, capture_process=adapter) as station:
        (camera,) = station.ask("GET", "/cameras/scan")[1]["cameras"]
        station.ask("POST", "/cameras/roles", {"cameras": [{**camera, "role": "scene"}]})
        status, answer = station.ask("POST", "/scene-camera-profile", {"profile": "tower_v1"})
        assert status == 409 and without_rate(answer["message"]) == without_rate(directly)
        assert answer["scene_camera_profile"] == station.kit.read().scene_camera_profile == kit_state.LEGACY
        (report,) = [line for line in station.log() if "Turm-Kamera-Prüfung" in line]
        assert without_rate(report) == without_rate("[INFO] " + said[0])
        assert "[INFO] " + texts_de.PROBE_STARTED_DE in station.log()


def test_a_tower_that_works_is_chosen_and_kept_while_the_lesson_runs(tmp_path):
    adapter = capture_rig.Adapter(capture_rig.Stage(tmp_path / "pc", [{"name": "tower", "fps": 30.0}]))
    with Station(tmp_path, capture_process=adapter) as station:
        (camera,) = station.ask("GET", "/cameras/scan")[1]["cameras"]
        station.ask("POST", "/cameras/roles", {"cameras": [{**camera, "role": "scene"}]})
        tower = {"profile": "tower_v1"}
        assert station.ask("POST", "/scene-camera-profile", tower) == (
            200, {"ok": True, "scene_camera_profile": "tower_v1", "message": station_texts.TOWER_ON_DE})
        assert station.ask("POST", "/environment/start", {})[0] == 200
        opened = len(adapter.stage.seen("opens"))
        assert station.ask("POST", "/scene-camera-profile", tower)[1]["message"] == station_texts.STOP_FIRST_DE
        assert station.ask("POST", "/scene-camera-profile", {"profile": "legacy"})[0] == 200
        assert station.kit.read().scene_camera_profile == "legacy" and len(adapter.stage.seen("opens")) >= opened


@pytest.mark.parametrize("fails, sentence", [("probe_scene_camera", "SCENE_PROBE_FAILED_DE")])
def test_a_probe_that_raises_is_said_as_the_setup_window_said_it(monkeypatch, tmp_path, fails, sentence):
    import multiprocessing

    def raises(*given, **more):
        raise RuntimeError("a driver's fault")
    monkeypatch.setattr(camera_bridge, fails, raises)
    pc = fake_pc.PC()
    said: list = []
    _, sink = multiprocessing.Pipe(duplex=False)
    cameras = camera_owner.Cameras(pc.open_source, pc.plugged, pc.why_not, lambda: False)
    operations = ops.Operations(lambda event, **fields: said.append((event, fields)), cameras, sink, opencv.Verdict(""))
    operations.do({"event": "probe", "device": "x", "arrived": 1})
    (_, result) = capture_rig.wait_until(lambda: next((one for one in said if one[0] == "probe_result"), None))
    sink.close()                                 # both threads end with the process of the product: the writer finds the station gone,
    operations.previews._outbox.end(0)
    cameras.plugged = sys.exit                   # and the look its last one
    assert result == {"reason_de": SENTENCES[sentence], "log_de": "", "stopped": False}


def test_nobody_holds_a_copy_of_a_probe_s_sentence():
    sentences = [*SENTENCES.values(), camera_bridge.SCENE_OPEN_FAILED_DE, camera_bridge._NOT_ACTIVATED_DE]
    parts = {part.strip() for text in sentences for part in re.split(r"\{\w+(?::[^}]*)?\}", text) if len(part.strip()) > 25}
    assert len(parts) >= len(sentences)
    files = [path for path in (REPO / "native").rglob("*.py") if path.relative_to(REPO / "native").parts[0] != "tests"]
    assert {"engine", "capture"} <= {path.relative_to(REPO / "native").parts[0] for path in files}
    literals = [(path, node.value) for path in files for node in ast.walk(ast.parse(path.read_text("utf-8")))
                if isinstance(node, ast.Constant) and isinstance(node.value, str)]
    assert [(path.name, part) for path, value in literals for part in parts if part in value] == []


def test_windows_own_reason_takes_the_place_of_a_guess(tmp_path):
    """Release 2.41 names two causes for a camera that does not open; Windows says which one it is."""
    adapter = capture_rig.Adapter(capture_rig.Stage(tmp_path / "pc", [{"name": "tower", "refuses": mf_devices.E_ACCESSDENIED}]))
    with Station(tmp_path, capture_process=adapter) as station:
        (camera,) = station.ask("GET", "/cameras/scan")[1]["cameras"]
        station.ask("POST", "/cameras/roles", {"cameras": [{**camera, "role": "scene"}]})
        assert station.ask("POST", "/scene-camera-profile", {"profile": "tower_v1"})[1]["message"] == (
            texts_de.CAPTURE_PRIVACY_DE + " " + camera_bridge._NOT_ACTIVATED_DE)
