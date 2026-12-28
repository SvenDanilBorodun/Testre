# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Who has the arm while the leader leads, and who when it does not (spec C, C5-02), on the whole robot tier with spec B's arm link,
its board and a leader whose servos are simulated (``tools/studio_lesson.py``): what a student presses, what he reads, and what
reaches the board.

The node's five gates are as they were; what they ask is another (``CollisionMonitorMixin.leader_appears_active``)."""

from __future__ import annotations

import ast
import json
from pathlib import Path
import sys
import time

import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE / "tools"), str(HERE)]
import family  # noqa: E402
import product_path  # noqa: E402,F401  (the app's roots)
import studio_lesson as studio  # noqa: E402
from edubotics_boardproto import texts_de as spec_b  # noqa: E402
from edubotics_robot import texts_de  # noqa: E402
import reference_paths  # noqa: E402

pytestmark = pytest.mark.stack
sys.path.append(reference_paths.abspath(reference_paths.SERVER_PACKAGE_PARENT))
from physical_ai_server.data_processing import record_texts_de  # noqa: E402
from physical_ai_server.inference import cloud_texts_de  # noqa: E402

HOLDER = (0.0, 0.64, 0.64, 0.0, 0.0, 0.9)        # where the leader is when nobody holds it


def wait_for(seconds: float) -> dict:
    return {"type": "edubotics_wait_seconds", "fields": {"SECONDS": seconds}}


MOVES = (studio.GO_HOME, wait_for(0.1))
POINTS = json.dumps([[0.0, 0.64, 0.64, 0.0, 0.0, 0.9, 0.0], [0.1, 0.7, 0.7, 0.0, 0.0, 0.9, 1.0]])
CLOUD_START = {"session_token": "s" * 43, "edge_token": "e" * 32, "task_info": {
    "task_name": "modell", "task_type": "inference", "user_id": "anna", "task_instruction": ["Lege den Würfel ab."], "fps": 30}}
RECORD_START = {"command": 1, "task_info": {
    "task_name": "x", "task_type": "record", "user_id": "anna", "task_instruction": ["x"], "fps": 30, "warmup_time_s": 1,
    "episode_time_s": 2, "reset_time_s": 1, "num_episodes": 1, "push_to_hub": False, "private_mode": True,
    "use_optimized_save_mode": True}}
# A cloud run on a V1 is feat/native-v1-models'; the gate is behind the question whether the robot has one.
A_V1_THAT_INFERS = ("(lambda n, d: setattr(n, '_arm_profile', d.replace(n._arm_profile, capabilities=d.replace("
                    "n._arm_profile.capabilities, inferable=True))))(node('physical_ai_server'), __import__('dataclasses')) or 1")


@pytest.fixture(autouse=True)
def nobody_is_left(tmp_path):
    yield
    family.nobody_is_left(tmp_path)


def orders(lesson) -> list:
    """What the board was asked for so far, but heartbeats and the leader's own setpoints."""
    with lesson.board.held():
        return [frame[1] for frame in lesson.board.softboard.host_frames if frame[1] not in ("HEARTBEAT", "SETPOINT")]


def says(lesson) -> dict:
    return json.loads(lesson.page.heard["/edubotics/teleop_state"][-1]["data"])


@pytest.fixture
def led(tmp_path):
    with studio.Lesson(tmp_path, leader=HOLDER) as lesson:
        lesson.page.subscribes("/edubotics/teleop_state", "std_msgs/msg/String")
        lesson.activates()
        assert says(lesson)["teleop"] is True and lesson.page.cards()[-1]["has_leader"] is True
        yield lesson


def test_a_real_program_is_refused_while_teleop_is_on(led):
    """And everything else that would move the arm, each with the sentence it had; what moves nothing is not. Then the leader is
    switched off, and each of them works at once."""
    page = led.page
    assert page.inside(A_V1_THAT_INFERS)
    before = orders(led)
    refused = {"a program": led.tries_to_start(*MOVES)[1], "a jog": led.jogs(delta=0.05), "the way home by hand": led.jogs(mode="home"),
               "guiding": led.guides(True), "a recording by hand": led.records("start"), "a playback": led.plays(POINTS),
               "a cloud run": page.call("/edubotics/cloud_inference/start", **CLOUD_START)}
    assert not [what for what, answer in refused.items() if answer["success"]], refused
    assert refused["a program"]["message"].startswith("Roboter Studio kann nicht starten, solange der Leader-Arm aktiv ist.")
    assert refused["a cloud run"]["message"] == cloud_texts_de.LEADER_ACTIVE_DE
    by_hand = {answer["message"] for what, answer in refused.items() if what not in ("a program", "a cloud run")}
    assert len(by_hand) == 1 and by_hand.pop().startswith("Handbetrieb nicht möglich, solange der Leader-Arm aktiv ist.")
    assert page.notices() == [], "the page shows each answer itself"

    simulated = {"blocks": {"languageVersion": 0, "blocks": [studio.stack(wait_for(0.1))]}, "variables": [], "zones": [], "tempo": 1,
                 "trajectories": {}, "destinations": [], "sim": {"enabled": True, "objects": []}}
    started = page.call("/workflow/start", workflow_json=json.dumps(simulated), workflow_id="simulated")
    assert started["success"], started
    assert led.end_of("simulated") == ("finished", "")
    assert led.guides(False)["success"], "locking the arm"
    assert led.captures("Position 1")["success"]
    mark = page.call("/workshop/mark_destination", camera="scene", pixel_x=320, pixel_y=240, label="Ziel")
    assert "Leader" not in mark["message"], mark
    assert led.records("start_leader")["success"], "Vormachen with the leader needs it"
    time.sleep(0.5)
    assert led.records("cancel_leader")["success"]
    assert orders(led) == before, "none of them asked the board for anything"
    assert led.kernel()["state_name"] == "teleop" and says(led)["teleop"] is True

    assert led.presses_leader("disable")["ok"]
    assert led.jogs(delta=0.2, duration_s=0.6)["success"], "at once"
    assert led.pose()[0] == pytest.approx(HOLDER[0] + 0.2, abs=0.02)
    assert led.end_of(led.starts(*MOVES)) == ("finished", "")
    assert not led.records("start_leader")["success"], "nobody leads"
    assert led.plays(POINTS)["success"]
    page.until(lambda: led.guides(True)["success"], 20.0)            # the playback is answered when it begins
    assert led.kernel()["torque_mask"] == 0
    refused_limp = led.presses_leader("enable")
    assert (refused_limp["ok"], refused_limp["message"]) == (False, texts_de.LOCK_THE_ARM_FIRST_DE)
    assert led.guides(False)["success"]
    assert led.presses_leader("enable")["ok"] and says(led)["teleop"] is True
    assert not led.jogs(delta=0.05)["success"]


def test_a_take_with_the_leader_is_what_the_arm_did_and_can_be_played(led):
    """„Vormachen“: the page offers the leader for it wherever the station says that it leads."""
    from edubotics_boardproto import texts_de as said_by_the_arm_link

    there = (0.4, 0.9, 0.8, 0.2, 0.0, 0.5)

    def goes(seconds: float):
        begun = time.monotonic()
        return lambda now: [a + (b - a) * min(1.0, (now - begun) / seconds) for a, b in zip(HOLDER, there)]
    assert led.records("start_leader")["success"]
    led.hand = goes(1.5)
    time.sleep(2.2)
    take = led.records("stop_leader")
    points = json.loads(take["points_json"])["points"]             # the six joints and when
    assert take["success"] and take["sample_count"] == len(points) >= 25, take
    assert points[-1][:6] == pytest.approx(there, abs=0.05) and points[0][:6] == pytest.approx(HOLDER, abs=0.05)

    assert led.records("start_leader")["success"]
    led.board.link._leader_lost(OSError("the plug is out"), led.board.link.leader)
    led.page.until(lambda: says(led)["teleop"] is False)
    lost = led.page.until(lambda: not (answer := led.records("stop_leader"))["success"] and answer)
    assert lost["sample_count"] == 0 and "Leader" in lost["message"], lost
    assert any(said_by_the_arm_link.sentence("leader_lost").removeprefix("[WARNUNG] ") in said for said in led.page.notices())

    assert led.jogs(mode="home")["success"] and led.plays(json.dumps(points))["success"]
    led.page.until(lambda: led.goals.standing() == pytest.approx(points[-1][:6], abs=0.01), 30.0)      # the arm hangs beside that


@pytest.mark.parametrize("ticks", [20.0, 42.0])
def test_an_arm_with_weight_is_led_let_go_and_led_again_without_sinking(tmp_path, ticks):
    """A sound V1 is expected to hang by 18 to 24 ticks, the tower guard counts on 42. What is read of such an arm is not where it was
    sent: a start by the reading took it for elsewhere, and dropped it by as much again before the slow way began."""
    with studio.Lesson(tmp_path, leader=HOLDER, hangs=ticks) as lesson:
        since = lesson.goals.now()
        lesson.activates()
        elbow = [told.rad for told in lesson.goals.after(since) if told.joint == 2]
        there = next(n for n, rad in enumerate(elbow) if abs(rad - HOLDER[2]) < 0.002)
        assert max(abs(rad - HOLDER[2]) for rad in elbow[there:]) < 0.005, "the way home alone: the leader is in its holder"
        with lesson.board.held():
            assert abs(lesson.mat.pose()[2] - HOLDER[2]) > ticks * 0.0015 * 0.8, "it does hang"
        lesson.hand = (0.3, 1.0, 0.8, -0.3, 0.0, 0.5)
        lesson.page.until(lambda: lesson.goals.standing() == pytest.approx(lesson.hand, abs=0.002))
        led, asked = lesson.goals.standing(), orders(lesson).count("TRAJ")
        for _ in range(3):
            assert lesson.presses_leader("disable")["ok"] and lesson.goals.standing() == led
            assert lesson.presses_leader("enable")["ok"] and lesson.goals.standing() == led
        assert orders(lesson).count("TRAJ") == asked, "there is no way to go"

        assert lesson.presses_leader("disable")["ok"]
        lesson.hand, since = (0.0, 0.8, 0.6, 0.0, 0.0, 0.9), lesson.goals.now()
        assert lesson.presses_leader("enable")["ok"] and orders(lesson).count("TRAJ") > asked
        assert lesson.goals.largest_step(since) < 0.02, "1 rad/s, and no drop at its begin"


OVER_THE_CUBE = (0.0, 0.016, 0.049, -0.781, 0.0)     # the claw's tip 2 cm over the table, 20 cm in front of the arm
CARRIED = (0.0, 1.0, 1.0, -0.3, 0.0)                 # in front of it, 19 cm high, far from the camera tower


@pytest.fixture
def squeezes(tmp_path, monkeypatch):
    """The leader has led the V1 to a wide cube, closed on it and carries it. The leader's own claw holds nothing: it is closed further."""
    monkeypatch.setattr(studio, "ON_THE_CUBE_RAD", 0.5)
    with studio.Lesson(tmp_path, leader=HOLDER) as lesson:
        lesson.mat.cubes[20] = lesson.mat.claw(lesson.mat.hanging([*OVER_THE_CUBE, 0.8]))[:2]
        lesson.activates()
        for pose in ((*CARRIED, 0.8), (*OVER_THE_CUBE, 0.8), (*OVER_THE_CUBE, 0.05), (*CARRIED, 0.05)):
            begun, comes_from = time.monotonic(), list(lesson.hand(time.monotonic()) if callable(lesson.hand) else lesson.hand)
            lesson.hand = lambda now, a=comes_from, b=pose, begun=begun: [x + (y - x) * min(1.0, now - begun) for x, y in zip(a, b)]
            lesson.page.until(lambda pose=pose: lesson.goals.standing() == pytest.approx(pose, abs=0.002))
            time.sleep(0.3)
        assert lesson.mat.held == 20 and lesson.pose()[5] - 0.05 > 0.3, "further than any start allows"
        yield lesson


def test_a_leader_that_was_let_go_of_leads_again_with_the_cube_in_the_claw(squeezes):
    """By where the claw stands, and not where it is told to be, „Leader verbinden“ told the student each time to hold the leader still."""
    told, asked = squeezes.goals.standing(), orders(squeezes).count("TRAJ")
    for _ in range(3):
        assert squeezes.presses_leader("disable")["ok"]
        said = squeezes.presses_leader("enable")
        assert said["ok"], said
        assert squeezes.goals.standing() == told and squeezes.mat.held == 20
    assert orders(squeezes).count("TRAJ") == asked, "there is no way to go"

    assert squeezes.presses_leader("disable")["ok"]
    squeezes.hand = (0.4, *CARRIED[1:], 0.05)
    said = squeezes.presses_leader("enable")
    assert said["ok"] and squeezes.mat.held == 20, said
    assert squeezes.pose()[0] == pytest.approx(0.4, abs=0.02), "the slow way, with the cube"


def test_a_leader_in_a_hand_is_held_still_enough(squeezes):
    """No hand rests. As long as it stays about where it is every start is one, the first step is within the start's bound, and the
    cube stays in the claw."""
    for number, rad_s in enumerate((0.03, 0.08, 0.08, 0.15, 0.15, 0.15)):
        assert squeezes.presses_leader("disable")["ok"]
        base = (0.4, 0.0)[number % 2]                                # the slow way each time
        squeezes.hand, since = studio.in_a_hand((base, *CARRIED[1:], 0.05), rad_s, seed=number), squeezes.goals.now()
        said = squeezes.presses_leader("enable")
        assert said["ok"], (rad_s, said)
        assert squeezes.goals.largest_step(since) < 0.33 and squeezes.mat.held == 20, "the bound counts from where the arm hangs, 0.03 below"


@pytest.mark.parametrize("joint, no_further, there, says", [
    (0, 0.3, (0.8, 1.0, 1.0, -0.3, 0.0, 0.9), texts_de.FOLLOWER_HELD_UP_DE),            # a box beside it
    (1, 1.5, (0.0, 1.9, 1.0, -0.3, 0.0, 0.9), texts_de.LEADER_TOO_LOW_DE)])             # the table
def test_what_holds_the_arm_itself_is_named_and_not_the_leader(led, joint, no_further, there, says):
    """The leader has led the arm against something, which holds it 0.4 rad and more off its goal. That is where the arm stands, and no
    student holds a leader stiller for it."""
    with led.board.held():
        led.board.arm.block(joint, highest=no_further)
    begun = time.monotonic()
    led.hand = lambda now: [a + (b - a) * min(1.0, now - begun) for a, b in zip(HOLDER, there)]
    led.page.until(lambda: led.goals.standing() == pytest.approx(there, abs=0.002))
    time.sleep(0.5)
    assert led.pose()[joint] == pytest.approx(no_further, abs=0.01)
    assert led.presses_leader("disable")["ok"]
    said = led.presses_leader("enable")
    assert (said["ok"], said["message"]) == (False, says)
    assert led.kernel()["state_name"] == "hold"


@pytest.mark.parametrize("press", ["Leader verbinden", "Roboter aktivieren"])
def test_stopp_on_the_way_to_the_leader_stops_the_arm(tmp_path, press):
    """„Stopp“ is the leader's switch, and says „hält seine Stellung“. The arm has to, also before it follows."""
    far = (0.9, *CARRIED[1:], 0.9)
    with studio.Lesson(tmp_path, leader=HOLDER) as lesson:
        if press == "Leader verbinden":
            lesson.activates()
            assert lesson.presses_leader("disable")["ok"]
            lesson.hand = far
            asked = lesson.asks_leader("enable")
        else:
            lesson.hand = far
            assert lesson.page.call("/edubotics/activate")["success"]
        lesson.page.until(lambda: lesson.goals.standing()[0] > 0.3)
        said, stood = lesson.presses_leader("disable"), lesson.goals.standing()
        assert (said["ok"], said["message"]) == (True, texts_de.LEADER_IS_OFF_DE)
        assert lesson.stands() and lesson.goals.standing() == stood and 0.3 < stood[0] < 0.8, "it was on its way, and goes no further"
        assert lesson.kernel()["state_name"] == "hold" and lesson.page.cards()[-1]["has_leader"] is False
        if press == "Leader verbinden":
            assert lesson.leader_answers(asked)["ok"] is False
            assert lesson.jogs(delta=0.05)["success"], "the robot is active"
        else:
            lesson.activates()
        assert lesson.presses_leader("enable")["ok"] and lesson.kernel()["state_name"] == "teleop"


def test_a_program_that_moves_the_arm_keeps_the_leader_away(led):
    assert led.presses_leader("disable")["ok"]
    name = led.starts(studio.GO_HOME, wait_for(3.0), studio.GO_HOME)
    led.page.until(lambda: led.said_of(name))
    answer = led.presses_leader("enable")
    assert (answer["ok"], answer["message"]) == (False, texts_de.PROGRAM_HAS_THE_ARM_DE)
    assert led.end_of(name) == ("finished", "")
    assert led.presses_leader("enable")["ok"]


def test_a_cloud_run_ends_when_the_leader_leads(led):
    """Nothing in the app lets the two meet; the node's own look, once a second, is behind that."""
    page = led.page
    assert led.presses_leader("disable")["ok"] and page.inside(A_V1_THAT_INFERS)
    page.inside("setattr(node('physical_ai_server'), '_preflight_contract', lambda *given: None) or 1")
    started = page.call("/edubotics/cloud_inference/start", **CLOUD_START)
    assert started["success"], started
    refused = led.presses_leader("enable")
    assert (refused["ok"], refused["message"]) == (False, texts_de.RUN_HAS_THE_ARM_DE)
    page.inside("setattr(node('physical_ai_server').communicator, '_teleop_state', {'teleop': True, 'leader': 'ok'}) or 1")
    begun = time.monotonic()
    page.until(lambda: cloud_texts_de.LEADER_BECAME_ACTIVE_DE in page.notices(), 10.0)
    assert time.monotonic() - begun < 1.0 + 1.0, "a second, one tick, and the way to the page"


def test_a_kit_without_a_leader_activates_to_home_and_runs_a_program(tmp_path):
    """Owner R6. And a leader that is plugged in afterwards leads without a new start."""
    with studio.Lesson(tmp_path) as lesson:
        page = lesson.page
        page.subscribes("/edubotics/teleop_state", "std_msgs/msg/String")
        lesson.activates()
        assert orders(lesson).count("TRAJ") >= 1 and lesson.goals.standing() == pytest.approx(studio.HOME, abs=0.002)
        assert page.cards()[-1]["message"] == "Der Roboter ist aktiv." and page.cards()[-1]["has_leader"] is False
        assert {step["step"] for step in page.cards()} == {"", "home"}
        assert (says(lesson)["teleop"], says(lesson)["leader"]) == (False, "absent")
        row = page.said("arm_state")[-1]
        assert (row["leader_state"], row["leader_code"], row["follower_only"], row["leader_busy"]) == ("absent", "leader_absent", True, False)

        assert lesson.end_of(lesson.starts(*MOVES)) == ("finished", "")
        assert lesson.jogs(delta=0.1)["success"] and lesson.guides(True)["success"] and lesson.guides(False)["success"]
        assert page.inside(A_V1_THAT_INFERS)
        assert page.call("/edubotics/cloud_inference/start", **CLOUD_START)["message"] != cloud_texts_de.LEADER_ACTIVE_DE
        page.until(lambda: not page.inside("node('physical_ai_server').on_inference"))

        before = orders(lesson)
        answer = lesson.presses_leader("enable")
        assert (answer["ok"], answer["message"]) == (False, spec_b.sentence("leader_absent"))
        assert "MODE" not in orders(lesson)[len(before):]
        start = page.call("/task/command", **RECORD_START)
        assert start == {"success": False, "message": record_texts_de.LEADER_MISSING_START_DE}


@pytest.mark.parametrize("servo, register, value, size, code, says", [
    (13, 16, 1000, 2, "leader_fingerprint", spec_b.sentence("leader_fingerprint", sid=13)),               # factory Max_Torque_Limit
    (12, 48, 1000, 2, "leader_fingerprint", spec_b.sentence("torque_limit_ram", sid=12, read=1000)),      # its working memory's
    (11, 40, 1, 1, "leader_torqued", spec_b.sentence("leader_torqued"))], ids=["max_torque", "torque_limit_ram", "leader_torqued"])
def test_a_leader_that_is_not_limp_is_named_and_the_robot_is_active_without_it(tmp_path, servo, register, value, size, code, says):
    """It is shown and never repaired, and it keeps nobody from the robot (``D-20261227-a-leader-s-fault-costs-no-activation``)."""
    with studio.Lesson(tmp_path, leader=HOLDER) as lesson:
        page, leader = lesson.page, lesson.board.leader
        with lesson.board.held():
            leader.servo(servo).poke(register, value, size)
            leader.write_log.clear()
        lesson.activates()
        assert (page.cards()[-1]["message"], page.cards()[-1]["has_leader"]) == (texts_de.lead_again(says), False)
        page.until(lambda: page.said("arm_state")[-1]["leader_message"] == says)
        assert (page.said("arm_state")[-1]["leader_code"], page.said("arm_state")[-1]["leader_state"]) == (code, "ok")
        assert lesson.kernel()["state_name"] == "hold" and "MODE" not in orders(lesson)[orders(lesson).index("TRAJ") + 1:], "asked once"

        assert lesson.end_of(lesson.starts(*MOVES)) == ("finished", ""), "at once"
        lesson.board.press_the_key()
        page.state("failed", 10.0)
        lesson.board.press_the_key(False)
        lesson.activates()
        assert lesson.jogs(delta=0.05)["success"], "behind a stop as well"
        answer = lesson.presses_leader("enable")
        assert (answer["ok"], answer["message"]) == (False, says)
        assert lesson.presses_leader("check")["message"] == says
        assert lesson.jogs(delta=0.05)["success"], "still"
        assert lesson.presses_leader("disable")["ok"]
        lesson.activates()
        assert page.cards()[-1]["message"] == "Der Roboter ist aktiv.", "who has switched it off reads nothing of it"
        assert leader.write_log == []


# ── the gates themselves ────────────────────────────────────────────────────────────────────────────────────

SITES = {"_cloud_leader_active", "_manual_leader_blocks", "workshop_record_callback", "_leader_teach_sample", "_launch_workflow"}


def test_the_node_s_five_gates_ask_the_one_question_and_nobody_else_does():
    tree = ast.parse(Path(reference_paths.abspath(reference_paths.SERVER_NODE)).read_text(encoding="utf-8"))
    asks = {function.name for function in ast.walk(tree) if isinstance(function, ast.FunctionDef)
            if any(isinstance(node, ast.Constant) and node.value == "leader_appears_active" for node in ast.walk(function))}
    assert asks == SITES
    assert "teleop_state" not in {node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute)}
