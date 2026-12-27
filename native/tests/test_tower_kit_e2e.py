# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The tower kit's first lesson in the native app (spec C, C4-11): from „noch nicht eingemessen“ to a program that moves the arm.

The real robot tier in a process of its own (``tools/kit_tier.py``): pictures of a whole kit go in through the camera ingest,
the real detector finds the markers, today's mat check judges them against the calibration this account's folder holds, and
the page asks and hears over the real rosbridge. The arm is ``fake_link``'s, so the file runs on every platform."""

from __future__ import annotations

import json
from pathlib import Path
import sys

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parent / "tools"), str(Path(__file__).resolve().parent)]
import capture_rig  # noqa: E402
import family  # noqa: E402
import kit_tier  # noqa: E402
from edubotics_proc import kit_calib  # noqa: E402
from edubotics_station import ports  # noqa: E402
from physical_ai_server.workflow import scene_fixture  # noqa: E402
from physical_ai_server.workflow.autocal import store, texts_de  # noqa: E402
from test_robot_tier_boot import tier_environment  # noqa: E402

pytestmark = pytest.mark.stack
SECOND_ARM = "020000000002"
# Pin a place in the printed zone, go there.
PROGRAM = json.dumps({"blocks": {"languageVersion": 0, "blocks": [{
    "type": "edubotics_destination_pin", "fields": {"NAME": "P", "X": "0.20", "Y": "0.0", "Z": "0.05"},
    "next": {"block": {"type": "edubotics_move_to", "inputs": {"DESTINATION": {"block": {
        "type": "edubotics_destination_ref", "fields": {"NAME": "P"}}}}}}}]}})
ENDS = ("finished", "error", "stopped")


@pytest.fixture(autouse=True)
def nobody_is_left(tmp_path):
    yield
    family.nobody_is_left(tmp_path)


@pytest.fixture
def starts(tmp_path):
    """``starts(profile, board)``: „Umgebung starten“ of this account, on this PC's own folders."""
    (tmp_path / "kit" / "calib").mkdir(parents=True)
    own = kit_calib.ensure_own_folder(tmp_path / "kit", ports.user_sid(), False)

    def start(profile: str = "tower_v1", **which) -> kit_tier.KitTier:
        return kit_tier.KitTier(tier_environment(
            tmp_path, EDUBOTICS_CALIB_DIR=str(own), EDUBOTICS_SCENE_CAMERA_PROFILE=profile), **which)
    start.folder = own
    return start


def runs(tier, name: str) -> dict:
    """The program's last word; the arm has to be at HOME."""
    said = tier.call("/workflow/start", workflow_json=PROGRAM, workflow_id=name)
    assert said["success"], (said, tier.tells())
    return tier.until(lambda: [heard for heard in tier.heard.get("/workflow/status", [])
                               if heard["workflow_id"] == name and heard["phase"] in ENDS], 60.0)[0]


def the_target_is_off(tier) -> dict:
    """The student has taken it off and says so. The last picture with it may still be on its way: a click that comes before is
    refused as long."""
    tier.until(lambda: tier.call("/calibration/start", step="mat_check")["message"] == texts_de.TARGET_NOT_CONFIRMED_DE, 30.0)
    assert tier.call("/calibration/start", step="target_removed") == {"success": True, "message": texts_de.OK_DE}
    return tier.calibration("ok")


def test_from_the_first_start_to_the_first_program(starts):
    """What the kit is bought for. The arm check itself is the bench's: here its result lies in the account's folder, as the
    service leaves it, and the next start finds it."""
    with starts() as tier:
        assert tier.sees().said("arm_check")[0]["code"] == "none"
        said = tier.call("/calibration/start", step="mat_check")
        assert said == {"success": False, "message": texts_de.NEEDS_ARM_CHECK_NONE_DE}
        assert tier.calibration("needs_arm_check/none")["message_de"] == texts_de.NEEDS_ARM_CHECK_NONE_DE
        said = tier.call("/calibration/status")
        assert (said["has_scene_handeye"], said["message"]) == (False, texts_de.NEEDS_ARM_CHECK_NONE_DE)
        refused = tier.call("/workflow/start", workflow_json=PROGRAM, workflow_id="too early")
        assert (refused["success"], refused["message"]) == (False, texts_de.NEEDS_ARM_CHECK_NONE_DE)
        guard = "node('physical_ai_server')._fixture_guard()"
        assert tier.inside(f"[{guard}.calibrated, {guard}.residual_m]") == [False, scene_fixture.TOWER_RESIDUAL_UNCALIBRATED_M["v1"]]
    store.Store(str(starts.folder)).write(kit_tier.an_arm_check())
    with starts() as tier:
        assert (tier.sees().said("arm_check")[0]["code"], tier.said("arm_check")[0]["present"]) == ("own", True)
        assert tier.call("/calibration/start", step="mat_check") == {"success": True, "message": texts_de.OK_DE}
        state = tier.calibration("ok")
        assert state["mat_check"]["tags_seen"] == 14 and state["mat_check"]["rms_px"] < 0.5, "seen, and not taken from anywhere"
        assert tier.inside(f"[{guard}.calibrated, {guard}.residual_m]") == [True, scene_fixture.TOWER_RESIDUAL_SERVER_M["v1"]]
        assert tier.call("/edubotics/activate")["success"]
        tier.state("active", 30.0)
        ended = runs(tier, "the first")
        assert (ended["phase"], ended["error"]) == ("finished", ""), tier.tells()
        there = tier.inside("node('physical_ai_server').communicator.get_latest_follower_joints()")
        assert there[0] == pytest.approx(0.0, abs=0.1) and there[1] > 0.8, "the arm is where the program sent it, not at HOME"
        tier.camera.shows = lambda look: kit_tier.the_dark()[0]          # somebody hangs a jacket over the tower
        tier.until(lambda: not tier.call("/calibration/start", step="mat_check")["success"], 30.0)
        dark = tier.call("/workflow/start", workflow_json=PROGRAM, workflow_id="in the dark")
        assert (dark["success"], dark["message"]) == (False, texts_de.TOO_DARK_DE)


class TheProductsCamera:
    """The product's own capture process, which opens the tower's camera of a simulated PC and sends to the tier's ingest."""

    def __init__(self, folder: Path, port: int) -> None:
        picture = folder / "mat.jpg"
        picture.write_bytes(kit_tier.the_mat()[0][0])
        self._process = capture_rig.CaptureProcess(folder / "pc", [{"name": "tower", "fps": 30.0, "shows": str(picture)}])
        self._process.__enter__()
        try:
            self._process.control.send("scan")
            (camera,) = self._process.wait_for("scan_result")[0]["cameras"]
            self._process.control.send("bridge_start", ingest_port=port, preamble=kit_tier.PREAMBLE, profile="tower_v1", used=["scene"],
                                       roles=[{**camera, "role": "scene"}])
        except BaseException:
            self.close()
            raise

    def close(self) -> None:
        self._process.__exit__()


def test_from_the_camera_to_the_arm_nobody_stands_in_for_the_product(starts, tmp_path):
    """The capture process and the robot tier together, as in the app: the camera is opened and its pictures sent by the one, taken
    and judged by the other."""
    store.Store(str(starts.folder)).write(kit_tier.an_arm_check())
    with starts(camera=lambda port: TheProductsCamera(tmp_path, port)) as tier:
        tier.sees().until(lambda: tier.call("/calibration/start", step="mat_check")["success"], 60.0)        # its camera has to prove itself first
        state = tier.calibration("ok")
        assert state["mat_check"]["tags_seen"] == 14 and state["mat_check"]["rms_px"] < 0.5 and state["camera"]["state"] == "streaming"
        assert tier.call("/edubotics/activate")["success"]
        tier.state("active", 30.0)
        assert runs(tier, "from the camera")["phase"] == "finished", tier.tells()


def test_a_student_measures_the_arm_and_the_next_start_knows_it(starts):
    """The arm check itself, with today's twenty poses and dwells: the pictures show the target where the arm holds it at that
    moment. What only the bench can say is how a real arm hangs and how sharp a real lens is."""
    with starts() as tier:
        tier.sees().subscribes("/joint_states", "sensor_msgs/msg/JointState")
        assert tier.call("/edubotics/activate")["success"]
        tier.state("active", 30.0)

        def the_target(look: int) -> tuple:
            now = tier.heard["/joint_states"][-1]
            joints = dict(zip(now["name"], now["position"]))
            return kit_tier.with_the_target([joints[f"joint{number}"] for number in range(1, 6)], look)
        tier.until(lambda: tier.heard.get("/joint_states"))
        tier.camera.shows = the_target
        tier.inside("listens()")
        begun = tier.call("/calibration/start", step="arm_check")
        assert begun["success"], begun
        tier.calibration("confirm_target_removed", 900.0)    # four minutes, most of them the arm's own
        claw, *moves = [points[-1][0] for _, points in tier.inside("_said")]
        assert len(moves) == 21 and min(moves) > 4.0, "twenty poses and the way home, each in one message"
        early = tier.call("/workflow/start", workflow_json=PROGRAM, workflow_id="with the target on")
        assert (early["success"], early["message"]) == (False, texts_de.TARGET_ATTACHED_DE), "it is in the picture"
        tier.camera.shows = lambda look: kit_tier.the_mat()[look % kit_tier.LOOKS]
        state = the_target_is_off(tier)
        assert state["quality"]["poses_used"] >= 18 and state["quality"]["rms_px"] < 0.5, state["quality"]
        assert runs(tier, "the first")["phase"] == "finished", tier.tells()
        told = tier.until(lambda: [said for said in tier.said("arm_check") if said["present"]])[-1]
        assert (told["code"], told["kind"]) == ("own", "arm_check")
    record = store.Store(str(starts.folder)).read("v1_studio").data
    assert record["board"] == kit_tier.ARM and record["target_removed"] is True
    with starts() as tier:
        assert tier.sees().said("arm_check")[0]["code"] == "own"
        assert tier.call("/calibration/start", step="mat_check") == {"success": True, "message": texts_de.OK_DE}


def test_another_arm_is_told_why_it_needs_an_arm_check(starts):
    """FAILS FIRST (C4-11b): „noch nicht eingemessen“, and the System page alone knew that somebody had plugged in another one."""
    store.Store(str(starts.folder)).write(kit_tier.an_arm_check())
    with starts(board=SECOND_ARM) as tier:
        assert tier.sees().said("arm_check")[0]["code"] == "other_arm"
        assert tier.call("/calibration/start", step="mat_check") == {"success": False, "message": texts_de.NEEDS_ARM_CHECK_NEW_ARM_DE}
        refused = tier.call("/workflow/start", workflow_json=PROGRAM, workflow_id="another arm's numbers")
        assert (refused["success"], refused["message"]) == (False, texts_de.NEEDS_ARM_CHECK_NEW_ARM_DE)
    with starts() as tier:
        assert tier.sees().call("/calibration/start", step="mat_check")["success"], "and the first one's was not lost"


def test_a_robot_without_the_tower_is_refused_with_its_reason(starts):
    """Any other scene camera: no program on the real arm, whatever lies in the folder, and nothing of the tower on the wire."""
    store.Store(str(starts.folder)).write(kit_tier.an_arm_check())
    with starts("legacy") as tier:
        for refused in (tier.sees().call("/calibration/start", step="mat_check"),
                        tier.call("/workflow/start", workflow_json=PROGRAM, workflow_id="no tower")):
            assert (refused["success"], refused["message"]) == (False, texts_de.CAMERA_NOT_TOWER_DE)
        assert "/edubotics/tower_state" not in tier.inside("bus()")["topics"]
