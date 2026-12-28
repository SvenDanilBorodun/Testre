# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Nothing moves before a student says so, and what ends an activation wins over what it does (spec C, C4-09, acceptances 1,
5, 9, 15; owner Q-C6, R4, R5, R6)."""

from __future__ import annotations

import contextlib
import ast
import json
import os
from pathlib import Path
import sys
import threading
import time

import pytest

TOOLS = Path(__file__).resolve().parent / "tools"
REPO = TOOLS.parents[2]
ENGINE = REPO / "native" / "engine"
sys.path.insert(0, str(TOOLS))
import product_path  # noqa: E402,F401  (the app's roots)
import reference_paths  # noqa: E402
from edubotics_boardproto import _generated as wire  # noqa: E402
from edubotics_boardproto import texts_de  # noqa: E402
from edubotics_robot import texts_de as ours  # noqa: E402

pytestmark = pytest.mark.stack
START = [0.0, 0.9, 0.9, 0.0, 0.0, 0.3]
HOME = [0.0, 0.64, 0.64, 0.0, 0.0, 0.9]
KEYS = sorted(set(wire.BITS["latch"]) - {"bus_fault"})


@pytest.fixture(autouse=True)
def nobody_waits_for_the_glide(monkeypatch):
    from bridge_rig import hurries

    hurries(monkeypatch)


@pytest.fixture
def in_real_time(nobody_waits_for_the_glide, monkeypatch):
    from bridge_rig import hurries

    hurries(monkeypatch, 1 / 8)


def rig_of(**how):
    from bridge_rig import Rig
    import fake_link

    return Rig(fake_link.FakeLink(START, **how))


@pytest.fixture
def rig():
    with rig_of() as rig:
        yield rig


def agent():
    import bridge_rig  # noqa: F401  (the shim first)
    from edubotics_robot.arm_bridge import driver

    return driver.agent


def energised(rig) -> list:
    return [call.at for call in rig.link.calls if call.what == "energise"]


# ── before the press ─────────────────────────────────────────────────────────────────────────────────────────

def test_nothing_is_sent_before_activate(rig):
    rig.ready()
    time.sleep(2.0)
    assert rig.link.asked() == [("connect", (5.0,)), ("energise", ())]
    assert list(rig.bridge.readings.newest.position) == START
    first = next(call for call in rig.link.calls if call.what == "heartbeat")
    assert first.at <= energised(rig)[0], "the engine sees the arm before it puts it under power"
    assert rig.states[-1] == {**agent().state_payload("idle", "", ours.ARM_IS_STIFF_DE, "v1_studio", False, True, 0),
                              "seq": rig.states[-1]["seq"]}


@pytest.mark.parametrize("profile", ["tower_v1", "legacy"])
def test_statement_is_published_without_an_arm(monkeypatch, profile):
    """Which scene camera this kit has is said from the first moment, and again every second (Appendix 2 T6): the camera's
    ingest waits for it whether an arm is there or not."""
    monkeypatch.setenv("EDUBOTICS_SCENE_CAMERA_PROFILE", profile)
    with rig_of(verdict="no_board") as rig:
        rig.until(lambda: len(rig.statements) >= 3, 5)
        assert {json.loads(said)["profile"] for said in rig.statements} == {profile}
        assert set(rig.statements) == {agent().profile_payload(os.environ).decode("utf-8")}


def environment_names() -> set:
    """Every ``EDUBOTICS_*`` name the product knows: the arm side's, the server package's and the native app's."""
    import re

    roots = [REPO / "robotis_ai_setup" / "docker", REPO / reference_paths.SERVER_PACKAGE, ENGINE]
    return {name for root in roots for path in root.rglob("*") if path.suffix in (".py", ".sh", ".yml") and path.is_file()
            for name in re.findall(r"\bEDUBOTICS_[A-Z0-9_]+\b", path.read_text("utf-8"))}


@pytest.mark.parametrize("value", ["0", "1", "false", "tower_v1", " "])
def test_no_setting_starts_a_motion_at_start(monkeypatch, value):
    """A setting, the kit's file and the IT's policy reach the robot tier as variables alone (``robot_env``), and a school's
    account may carry any name. All of them at once, and the retired gate by itself."""
    names = environment_names() - {"EDUBOTICS_ROBOT_TYPE"}
    assert len(names) > 60 and "EDUBOTICS_REQUIRE_ACTIVATION" in names
    for given in (names, {"EDUBOTICS_REQUIRE_ACTIVATION"}):
        with monkeypatch.context() as patch:
            for name in given:
                patch.setenv(name, value)
            with rig_of() as rig:
                rig.ready()
                time.sleep(0.5)
                assert rig.asked() == [("energise", ())]
                assert (rig.states[-1]["state"], rig.states[-1]["required"]) == ("idle", True)


def test_the_bridge_reads_two_variables():
    """The robot's type, for the card, and through the driver and the agent the scene camera's profile."""
    read = []
    for path in (ENGINE / "edubotics_robot" / "arm_bridge").glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text("utf-8"))):
            if isinstance(node, ast.Attribute) and node.attr in ("environ", "getenv"):
                read.append(path.name)
    assert sorted(read) == ["activation.py", "activation.py", "driver.py", "driver.py", "driver.py"]


# ── the arm comes under power ────────────────────────────────────────────────────────────────────────────────

def test_a_refused_boot_energise_retries_three_times_and_is_shown(rig):
    import fake_link

    sentence = fake_link.sentence("read")
    rig.link.answer("energise", "read", "read", "read", "read")
    rig.until(lambda: len(energised(rig)) == 3)
    time.sleep(2.2)
    tries = energised(rig)
    assert len(tries) == 3 and all(1.0 <= b - a <= 1.3 for a, b in zip(tries, tries[1:])), tries
    assert rig.state("failed")["message"] == sentence
    rig.row(follower_state="ok", follower_code="read", follower_message=sentence, torqued=False)
    answer = rig.activate()                      # it tries one itself
    assert (answer.success, answer.message, len(energised(rig))) == (False, sentence, 4)
    assert rig.states[-1]["message"] == sentence
    assert "trajectory" not in [what for what, _ in rig.asked()]
    assert rig.activate().success
    rig.state("active")
    rig.row(follower_state="ok", follower_code="ok", follower_message="", torqued=True)


@pytest.mark.parametrize("code", ["edge", "wrongway"])
def test_a_joint_that_stands_wrong_is_said_at_once_and_not_tried_again(rig, code):
    import fake_link

    rig.link.answer("energise", code)
    rig.until(lambda: rig.states and rig.states[-1]["message"] == fake_link.sentence(code))
    time.sleep(1.5)
    assert len(energised(rig)) == 1


def test_a_board_without_all_its_servos_says_which_and_goes_on_by_itself():
    """It gives no whole reading at all: what a student reads is what the board found, and so does who presses anyway."""
    import fake_link
    from bridge_rig import Rig
    from edubotics_proc.board_finding import Finding

    sentence = fake_link.sentence("missing")
    link = fake_link.FakeLink(START)
    link.sampling, link.found = False, Finding("missing", sentence)
    with Rig(link) as rig:
        rig.until(lambda: rig.states and rig.states[-1]["message"] == sentence)
        rig.row(follower_state="ok", follower_code="missing", follower_message=sentence, torqued=None)
        answer = rig.activate()
        assert (answer.success, answer.message, energised(rig)) == (False, sentence, []), "nobody saw how the arm stands"
        link.on_its_thread(lambda: setattr(link, "sampling", True))
        rig.until(lambda: rig.bridge.readings.newest and rig.bridge.readings.newest.state == "hold")
        assert len(energised(rig)) == 1 and rig.state("idle")


@pytest.mark.parametrize("code", ["read", "provision_fault", "not_probed", "bad_mode", "edge"])
def test_a_probe_that_heals_is_exactly_one_more_try(rig, code, monkeypatch):
    from edubotics_robot.arm_bridge import torque

    monkeypatch.setattr(torque, "RETRY_S", 0.25)             # a second: ``…_retries_three_times_and_is_shown``
    rig.link.answer("energise", *[code] * (3 if code in ("read", "not_probed") else 1))
    rig.until(lambda: rig.states and rig.states[-1]["state"] == "failed")
    if code in ("read", "not_probed"):
        rig.until(lambda: len(energised(rig)) == 3)
    tried = len(energised(rig))
    rig.link.on_its_thread(lambda: setattr(rig.link, "state", "provision_fault"))
    time.sleep(0.5)
    assert len(energised(rig)) == tried
    rig.link.on_its_thread(lambda: setattr(rig.link, "state", "limp"))
    rig.until(lambda: len(energised(rig)) == tried + 1)
    time.sleep(0.5)
    assert len(energised(rig)) == tried + 1
    assert rig.states[-1]["state"] == "idle", "what stood between the arm and its power is gone"


def test_a_bus_that_was_silent_is_a_probe_too(rig):
    """No whole reading comes while it is, so its healing is the first one after a second."""
    rig.link.answer("energise", "read", "read", "read")
    rig.until(lambda: len(energised(rig)) == 3)
    rig.link.on_its_thread(lambda: setattr(rig.link, "sampling", False))
    time.sleep(1.4)
    assert len(energised(rig)) == 3
    rig.link.on_its_thread(lambda: setattr(rig.link, "sampling", True))
    rig.until(lambda: len(energised(rig)) == 4)


@pytest.mark.parametrize("latch", ["idle_torque_off", "runaway", "servo_torque_lost"])
def test_what_the_board_let_go_of_waits_for_the_student(latch):
    """After five minutes without the app, or a joint that ran away: an energise would wipe the reason out."""
    import fake_link
    from bridge_rig import Rig

    link = fake_link.FakeLink(START)
    link.latches, link.sampling = frozenset({latch}), False
    with Rig(link) as rig:
        time.sleep(0.4)                          # the first reading says it, and it takes a moment to come
        link.sampling = True
        time.sleep(0.8)
        assert energised(rig) == [] and rig.states[-1]["message"] == rig.link.latch_sentence(latch)
        assert rig.activate().success
        rig.state("active")
        assert len(energised(rig)) == 1


def test_an_arm_the_student_let_go_of_stays_limp(rig):
    from std_srvs.srv import SetBool

    rig.link.answer("energise", "read", "read")
    rig.until(lambda: len(energised(rig)) == 1)
    assert rig.call(SetBool, "/dynamixel_hardware_interface/set_dxl_torque", data=False).success
    time.sleep(1.5)
    rig.link.on_its_thread(lambda: setattr(rig.link, "state", "provision_fault"))
    time.sleep(0.1)
    rig.link.on_its_thread(lambda: setattr(rig.link, "state", "limp"))
    time.sleep(0.5)
    assert len(energised(rig)) == 1 and rig.bridge.readings.newest.state == "limp"


def test_a_probe_that_heals_after_an_activation_leaves_the_arm_alone(rig):
    rig.ready()
    rig.activate()
    rig.state("active")
    tried = len(energised(rig))
    for state in ("provision_fault", "limp"):
        rig.link.on_its_thread(lambda state=state: setattr(rig.link, "state", state))
        time.sleep(0.3)
    assert len(energised(rig)) == tried


def test_the_student_s_off_is_the_last_word(rig):
    """It comes while a try by itself is on its way to the board, and does not wait for it: the try is not sent any more."""
    from std_srvs.srv import SetBool

    offs: list = []
    rig.link.meanwhile("energise", lambda: offs.append(rig.call(SetBool, "/v1/set_torque", data=False)))
    rig.until(lambda: offs)
    assert offs[0].success
    time.sleep(0.5)
    assert rig.asked() == [("energise", ()), ("torque_off", ())]
    assert rig.bridge.readings.newest.state == "limp"


def test_a_torque_on_that_was_handed_over_before_the_off_lets_go_again_itself(rig):
    """The „off“ lies behind it, and its answer comes late: whatever became of it, the last order is an „off“."""
    from std_srvs.srv import SetBool

    rig.ready()
    assert rig.call(SetBool, "/v1/set_torque", data=False).success
    before = len(rig.asked())
    rig.link.holds_back("energise", 0.5)
    press = threading.Thread(target=lambda: rig.call(SetBool, "/v1/set_torque", data=True))
    press.start()
    rig.until(lambda: len(rig.asked()) > before)
    time.sleep(0.1)
    assert rig.call(SetBool, "/v1/set_torque", data=False).success
    press.join()
    assert rig.asked()[before:] == [("energise", ()), ("torque_off", ()), ("torque_off", ())]
    rig.until(lambda: rig.bridge.readings.newest.state == "limp")


@contextlib.contextmanager
def nobody_reads_the_word_to_the_station(rig):
    rig.bridge.power._tell = lambda _within_s: False
    yield


def the_rail_is_taken(rig):
    """A movement is being handed over, and the arm link is late with its answer."""
    return rig.bridge.rail._lock


def another_torque_on_is_being_asked_for(rig):
    return rig.bridge.power._asking


NOBODY_LOOKED_AT_THE_ARM = (nobody_reads_the_word_to_the_station, the_rail_is_taken, another_torque_on_is_being_asked_for)


@pytest.mark.parametrize("why", NOBODY_LOOKED_AT_THE_ARM)
def test_the_node_is_not_refused_a_held_arm_because_nobody_looked_at_it(rig, why):
    """All three are ``station_silent``, and none says anything of the arm. A „no“ told the student to restart the environment and kept the
    hand control for half a minute."""
    from std_srvs.srv import SetBool

    rig.ready()
    asked = len(rig.asked())
    rig.bridge.motions.asks_for_the_torque = lambda: True
    with why(rig):
        answer = rig.call(SetBool, "/v1/set_torque", data=True)
    assert (answer.success, answer.message) == (True, "") and len(rig.asked()) == asked


@pytest.mark.parametrize("why", NOBODY_LOOKED_AT_THE_ARM)
def test_a_limp_arm_is_refused_when_nobody_could_switch_it_on(rig, why):
    from edubotics_robot import texts_de
    from std_srvs.srv import SetBool

    rig.free()
    assert rig.call(SetBool, "/v1/set_torque", data=False).success
    rig.until(lambda: rig.bridge.readings.newest.state == "limp")
    asked = len(rig.asked())
    rig.bridge.motions.asks_for_the_torque = lambda: True
    with why(rig):
        answer = rig.call(SetBool, "/v1/set_torque", data=True)
    assert (answer.success, answer.message) == (False, texts_de.STATION_SILENT_DE) and len(rig.asked()) == asked


def test_a_movement_that_still_goes_the_last_bit_of_its_way_is_not_stopped_by_the_next_one_s_torque_on(rig):
    from edubotics_robot.arm_bridge import driver
    from std_srvs.srv import SetBool

    rig.free()
    asked = len(rig.asked("trajectory"))
    points = [(0.0, list(rig.link.position)), (30.0, [0.5, *rig.link.position[1:]])]
    assert rig.link.trajectory(driver.node.JOINT_NAMES, points, "program", rig.link.stops).ok
    rig.until(lambda: rig.bridge.readings.newest.state == "moving")
    rig.bridge.motions.asks_for_the_torque = lambda: True
    assert rig.call(SetBool, "/v1/set_torque", data=True).success
    assert len(rig.asked("trajectory")) == asked and rig.link.state == "moving"


def test_an_arm_under_power_is_asked_for_where_only_the_board_can_answer(rig):
    """A servo that had lost its power and has it again: the torque-on clears what stands. Another mode: the board says that it is one."""
    import fake_link

    rig.ready()
    rig.link.latches = frozenset({"servo_torque_lost"})
    rig.until(lambda: rig.bridge.readings.newest.latches)
    asked = len(energised(rig))
    assert rig.bridge.power.now(rig.bridge.rail.generation).ok
    assert len(energised(rig)) == asked + 1 and rig.link.latches == frozenset()
    rig.link.on_its_thread(lambda: setattr(rig.link, "state", "setpoint"))
    rig.until(lambda: rig.bridge.readings.newest.state == "setpoint")
    answer = rig.bridge.power.now(rig.bridge.rail.generation)
    assert (answer.code, answer.sentence_de) == ("bad_mode", fake_link.sentence("bad_mode")) and len(energised(rig)) == asked + 2


def of_age(rig, seconds: float):
    """The last reading, as old as that by now."""
    newest = rig.bridge.readings.newest
    at = time.monotonic() - seconds
    return newest._replace(arrival_s=at, board_s=newest.board_s - seconds, measured_s=at)


@pytest.mark.parametrize("how", ("it grows old between two looks", "a backlog drains slowly"))
def test_a_press_goes_by_one_look_at_how_old_the_last_reading_is(rig, how):
    """GitHub's red after a stand-still of 0.45 s: the pupil read „keine Gelenkdaten … starte die Umgebung neu“ beside a healthy arm. A
    reading 0.48 s old passed the first look and was too old for the second; and of a backlog the first one to come was enough to stop
    waiting, and too old as well."""
    rig.ready()
    readings = rig.bridge.readings
    rig.link.sampling = False
    time.sleep(0.1)

    def comes(sample) -> None:
        rig.link.on_its_thread(lambda: readings.on_sample(sample))
    if how == "it grows old between two looks":
        comes(of_age(rig, 0.45))
        why_not = rig.bridge.activation._why_not
        rig.bridge.activation._why_not = lambda *seen: (time.sleep(0.15), why_not(*seen))[1]
    else:
        comes(of_age(rig, 1.0))
        pressed = time.monotonic()

        def drains() -> None:
            time.sleep(0.6)
            for number in range(1, 8):           # each of them was true behind the press, and more than half a second ago
                comes(of_age(rig, time.monotonic() - pressed - 0.01 * number))
                time.sleep(0.03)
            rig.link.sampling = True
        threading.Thread(target=drains).start()
    answer = rig.activate()
    rig.link.sampling = True
    assert answer.success, answer.message
    rig.state("active")


@pytest.mark.parametrize("the_arm_link", ("is well", "has lost the arm"))
def test_a_lock_that_nobody_could_look_at_in_time_says_what_helps(rig, the_arm_link):
    """„Arm festsetzen“ on a PC that stood still for a moment read „starte die Umgebung neu“; the next try goes. An arm that is gone has shut
    the rail, and that sentence says what leads out."""
    from edubotics_robot import texts_de
    from edubotics_robot.arm_bridge.link_iface import LinkState
    from std_srvs.srv import SetBool

    rig.free()
    assert rig.call(SetBool, "/v1/set_torque", data=False).success
    rig.until(lambda: rig.bridge.readings.newest.state == "limp")
    rig.bridge.power._let_go = None              # by a cable, and not by the student's hand: it is looked at first
    rig.link.sampling = False
    if the_arm_link == "has lost the arm":
        rig.link.on_its_thread(lambda: rig.link.on_link_state(LinkState("lost", "absent", "session", "")))
    rig.bridge.motions.asks_for_the_torque = lambda: True
    answer = rig.call(SetBool, "/v1/set_torque", data=True)
    assert (answer.success, answer.message) == (
        False, texts_de.STATION_SILENT_DE if the_arm_link == "is well" else texts_de.plain(rig.bridge.rail.shut_de)) and answer.message
    if the_arm_link == "is well":
        rig.link.sampling = True
        rig.until(lambda: rig.bridge.readings.now(0.1))
        assert rig.call(SetBool, "/v1/set_torque", data=True).success


IN_BETWEEN = {"the board restarted": lambda rig: rig.link.restart(holding=False),
              "somebody let go": lambda rig: rig.bridge.power.let_go(),
              "a servo lost its power": lambda rig: (setattr(rig.link, "one_lost_its_power", True),
                                                     rig.link.say("servo_torque_lost", "servo_torque_lost"))}


@pytest.mark.parametrize("what", IN_BETWEEN)
def test_what_happened_between_the_last_reading_and_the_press_counts_and_not_the_reading(rig, what):
    """The reading is young enough for the press and shows the arm held; what happened behind it is on nobody's reading yet."""
    rig.ready()
    asked = len(energised(rig))
    silent(rig)
    IN_BETWEEN[what](rig)
    assert rig.bridge.readings.newest.torqued, "nobody has read it yet"
    threading.Timer(0.3, lambda: setattr(rig.link, "sampling", True)).start()
    answer = rig.activate()
    assert answer.success, answer.message
    assert rig.state("active") and len(energised(rig)) == asked + 1


def test_a_backlog_that_shows_nothing_new_is_waited_for_no_longer_than_the_board_waits(rig):
    rig.ready()
    rig.link.sampling = False
    rig.link.on_its_thread(lambda: rig.bridge.readings.on_sample(of_age(rig, 2.0)))
    begun = time.monotonic()
    answer = rig.activate()
    assert (answer.success, answer.message) == (False, agent().MSG_NO_JOINTS) and 1.0 < time.monotonic() - begun < 2.5


def silent(rig) -> None:
    """No reading comes any more, and the last one shows an arm that is held."""
    assert rig.bridge.readings.newest.state == "hold" and rig.bridge.readings.newest.torqued
    rig.link.sampling = False
    time.sleep(0.05)


def test_a_reading_from_before_the_question_shows_nothing(rig):
    rig.ready()
    silent(rig)
    asked = len(rig.asked())
    assert rig.bridge.power.now(rig.bridge.rail.generation, 0.3).code == "no_readings" and len(rig.asked()) == asked


def test_an_arm_of_which_one_servo_has_no_power_is_not_held(rig):
    rig.ready()
    rig.link.one_lost_its_power = True
    rig.until(lambda: not rig.bridge.readings.newest.torqued)
    asked = len(energised(rig))
    assert rig.bridge.power.now(rig.bridge.rail.generation).ok and len(energised(rig)) == asked + 1


@pytest.mark.parametrize("its_number", ("is taken now", "is older than the question"))
def test_an_arm_that_was_let_go_of_behind_the_look_is_not_held(rig, its_number):
    """The late torque-on in its other form: the reading is right, and a moment later it is not. An „off“ takes its number before it is
    asked for, and who asks for the torque in between has set out behind it."""
    from std_srvs.srv import SetBool

    rig.ready()
    after = rig.bridge.readings.after

    def looks(*given):
        reading = after(*given)
        rig.bridge.readings.after = after
        assert reading.torqued
        assert (rig.call(SetBool, "/v1/set_torque", data=False).success if its_number == "is taken now" else rig.bridge.power.let_go().ok)
        return reading
    asked = len(energised(rig))
    rig.bridge.readings.after = looks
    answer = rig.bridge.power.now(rig.bridge.rail.generation)
    assert (answer.ok, answer.code) == (False, "overtaken") and len(energised(rig)) == asked
    rig.until(lambda: rig.bridge.readings.newest.state == "limp")


@pytest.mark.parametrize("the_off", ("is on its way", "got no answer in time"))
@pytest.mark.parametrize("asks", ("fest", "an activation"))
def test_a_press_behind_an_off_that_the_board_has_not_heard_is_no_yes_for_an_arm_that_goes_limp(rig, asks, the_off):
    """The arm link stands still, somebody lets go and presses again. What it had read comes first then, from after the question, and shows
    the arm held; the „off“ comes behind it. Who trusted the „yes“ took his hand away, and the arm fell."""
    from std_srvs.srv import SetBool

    rig.ready()
    held, goes_on, answers = rig.bridge.readings.newest, threading.Event(), {}
    rig.link._todo.put(lambda: goes_on.wait(20))
    off = threading.Thread(target=lambda: answers.update(off=rig.call(SetBool, "/v1/set_torque", data=False)))
    off.start()
    rig.until(lambda: "torque_off" in [what for what, _ in rig.asked()])
    if the_off == "got no answer in time":
        off.join(10)
        assert not answers["off"].success
    press = threading.Thread(target=lambda: answers.update(
        on=rig.call(SetBool, "/v1/set_torque", data=True) if asks == "fest" else rig.activate()))
    press.start()
    for _ in range(8):
        time.sleep(0.05)
        now = time.monotonic()
        rig.link.on_sample(held._replace(arrival_s=now, board_s=held.board_s + now - held.measured_s, measured_s=now))
    goes_on.set()
    off.join(10)
    press.join(10)
    if answers["on"].success:
        rig.until(lambda: rig.bridge.readings.newest.arrival_s > time.monotonic() - 0.1 and rig.bridge.readings.newest.torqued, 5)
        time.sleep(0.3)
        assert rig.link.state != "limp" and [what for what, _ in rig.asked() if what in ("torque_off", "energise")][-1] == "energise"


def test_an_off_whose_answer_got_lost_is_over_with_the_torque_on_behind_it(rig):
    """Else no reading ever counted again: each press would ask for the torque of a held arm, and with each the arm sinks."""
    rig.ready()
    rig.link.lose("torque_off")
    rig.bridge.power._seen = lambda _wanted: False           # nor is it seen that it went through
    assert not rig.bridge.power.let_go().ok
    del rig.bridge.power._seen
    assert rig.bridge.power.wanted()
    assert rig.bridge.power.now(rig.bridge.rail.generation).ok
    rig.until(lambda: rig.bridge.readings.newest.torqued and not rig.bridge.power.wanted())
    asked = len(energised(rig))
    assert rig.bridge.power.now(rig.bridge.rail.generation).ok and rig.bridge.power.there(0.5) and len(energised(rig)) == asked


def test_who_was_stopped_behind_the_look_at_a_held_arm_is_overtaken(rig):
    """The arm is as stiff as before, and what he set out for is over all the same."""
    from edubotics_robot import texts_de

    rig.ready()
    after = rig.bridge.readings.after

    def looks(*given):
        reading = after(*given)
        rig.bridge.readings.after = after
        rig.bridge.rail.interrupted(texts_de.ARM_LET_GO_DE)
        return reading
    asked = len(energised(rig))
    since = rig.bridge.rail.generation
    rig.bridge.readings.after = looks
    answer = rig.bridge.power.now(since)
    assert (answer.ok, answer.code) == (False, "overtaken") and len(energised(rig)) == asked


HAPPENS = {"nothing": lambda rig: None,
           "somebody lets go": lambda rig: rig.bridge.power.let_go(),
           "a servo loses its power": lambda rig: rig.link.say("servo_torque_lost", "servo_torque_lost"),
           "the board restarts": lambda rig: rig.link.restart(holding=False),
           "the cable is out": lambda rig: rig.link.link_state("lost", "absent", "session"),
           "more than a second goes by": lambda rig: time.sleep(1.3)}


@pytest.mark.parametrize("what", HAPPENS)
def test_where_nobody_could_look_the_last_reading_counts_only_until_something_happens(rig, what):
    rig.ready()
    silent(rig)
    HAPPENS[what](rig)
    assert rig.bridge.power.held_just_now() is (what == "nothing")


def test_a_held_arm_asks_nobody_and_waits_for_nobody(rig):
    """No torque comes on, so the station has nothing to hear, and no movement is stopped, so nobody has to wait for his turn."""
    rig.ready()
    told: list = []
    rig.bridge.power._tell = lambda within_s: told.append(within_s) or True
    begun = time.monotonic()
    assert rig.bridge.power.now(rig.bridge.rail.generation).ok
    assert told == [] and not rig.bridge.power.coming and time.monotonic() - begun < 0.3


def test_no_try_by_itself_comes_beside_a_press_or_after_the_student_s_off():
    from bridge_rig import Rig
    import fake_link

    with Rig(fake_link.FakeLink(START), spins=False) as rig:
        rig.bridge.heartbeat.beat()                 # nothing else beats here
        rig.until(rig.bridge.holds)
        rig.until(lambda: rig.bridge.readings.newest)
        with rig.bridge.power._asking:           # a press is on its way: the tick neither joins it nor waits for it
            rig.bridge.power.tick()
        assert energised(rig) == []
        rig.bridge.power.let_go()
        rig.bridge.power.tick()
        assert energised(rig) == [], "the student decided"


def test_a_student_s_on_leaves_nothing_to_try():
    from bridge_rig import Rig
    import fake_link

    with Rig(fake_link.FakeLink(START), spins=False) as rig:
        rig.bridge.heartbeat.beat()                 # nothing else beats here
        rig.until(rig.bridge.holds)
        rig.until(lambda: rig.bridge.readings.newest)
        assert rig.bridge.power.now(rig.bridge.rail.generation).ok
        rig.bridge.power.tick()
        assert len(energised(rig)) == 1


def test_a_refused_energise_is_the_service_s_answer_byte_for_byte(rig):
    import fake_link
    from std_srvs.srv import SetBool

    rig.ready()
    assert rig.call(SetBool, "/v1/set_torque", data=False).success       # one that is held is not asked for
    for code in ("edge", "provision_fault", "bad_mode"):
        rig.link.answer("energise", code)
        answer = rig.call(SetBool, "/v1/set_torque", data=True)
        assert (answer.success, answer.message) == (False, fake_link.sentence(code))
    answer = rig.call(SetBool, "/dynamixel_hardware_interface/set_dxl_torque", data=True)
    assert (answer.success, answer.message) == (True, "")


# ── the press ────────────────────────────────────────────────────────────────────────────────────────────────

def test_a_kit_without_a_leader_activates_to_home(rig):
    rig.ready()
    answer = rig.activate()
    assert (answer.success, answer.message) == (True, agent().MSG_STEP_HOME)
    state = rig.state("active")
    assert (state["message"], state["has_leader"]) == (agent().MSG_ACTIVE, False)
    assert list(rig.bridge.readings.newest.position) == pytest.approx(HOME)
    row = rig.row(follower_state="ok", torqued=True)
    assert (row["leader_state"], row["leader_code"], row["leader_message"]) == ("absent", "leader_absent", "")
    assert rig.notices() == []
    rig.link.link_state("ok", "ok", "ok")
    rig.row(leader_state="ok", leader_code="ok", leader_message="")
    assert rig.states[-1]["state"] == "active" and rig.states[-1]["has_leader"] is False, "it leads nothing before somebody presses"


@pytest.mark.usefixtures("in_real_time")
def test_the_card_goes_through_its_states_and_every_message_has_the_next_number(rig):
    rig.ready()
    rig.activate()
    rig.state("active")
    numbers = [state["seq"] for state in rig.states]
    assert numbers == sorted(set(numbers))
    stations = [state["state"] for at, state in enumerate(rig.states) if at == 0 or rig.states[at - 1]["state"] != state["state"]]
    assert stations == ["idle", "activating", "active"]
    assert all(json.loads(said) == json.loads(agent().profile_payload(os.environ)) for said in rig.statements)
    assert len(rig.statements) > 2, "said again every second"


def test_three_presses_are_one_activation(rig):
    rig.ready()
    answers: list = []
    rig.link.meanwhile("trajectory", lambda: answers.extend(rig.activate() for _ in range(2)))
    answers.insert(0, rig.activate())
    rig.until(lambda: len(answers) == 3)
    assert [answer.success for answer in answers] == [True, False, False]
    assert {answer.message for answer in answers[1:]} == {agent().MSG_BUSY}
    rig.state("active")
    assert [what for what, _ in rig.asked("energise")] == ["trajectory"]


def test_presses_at_the_same_moment_are_one_activation(rig):
    from std_srvs.srv import Trigger

    rig.ready()
    client = rig.page.create_client(Trigger, "/edubotics/activate")
    futures = [client.call_async(Trigger.Request()) for _ in range(4)]
    rig.until(lambda: all(future.done() for future in futures))
    assert sorted(future.result().success for future in futures) == [False, False, False, True]


def test_an_active_robot_may_be_activated_again(rig):
    rig.ready()
    for _ in range(2):
        assert rig.activate().success
        rig.state("active")
        time.sleep(0.1)
    assert [what for what, _ in rig.asked("energise")] == ["trajectory"] * 2


def test_an_activation_is_refused_while_a_cloud_run_drives(rig):
    rig.ready()
    rig.server.start_a_run()
    before = rig.asked()
    answer = rig.activate()
    assert (answer.success, answer.message) == (False, ours.RUN_IS_ON_DE)
    assert rig.asked() == before and rig.states[-1]["state"] == "idle", "the arm is well"


# ── what ends it ─────────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("latch", KEYS)
def test_a_latch_needs_a_new_activation_which_clears_exactly_it(rig, latch):
    rig.ready()
    rig.activate()
    rig.state("active")
    before = len(rig.asked("stop_on_path"))      # that is due whenever the card says that the robot is not activated
    rig.link.latch(latch)
    import fake_link

    # Spec B's asks the student to start the teleoperation again, and here it takes the activation (``Teleop.why``).
    says = ours.TELEOP_LOST_DE if latch == "teleop_lost" else fake_link.sentence(fake_link.EVENT_OF.get(latch, latch))
    assert rig.state("failed")["message"] == ours.over(says)
    time.sleep(0.3)
    assert rig.asked("stop_on_path")[before:] == [], "nobody but the student clears it"
    assert rig.activate().success
    rig.state("active")
    since = [(what, given) for what, given in rig.asked("stop_on_path")[before:] if what != "energise"]
    cleared = [] if latch in ("runaway", "servo_torque_lost", "idle_torque_off") and rig.link.latches == frozenset() and \
        since[0][0] != "clear_latch" else [("clear_latch", ((latch,),))]
    assert since[:-1] == cleared and since[-1][0] == "trajectory"
    assert not rig.bridge.readings.newest.latches


def test_every_latch_that_is_set_is_cleared_but_a_bus_fault(rig):
    rig.ready()
    for latch in ("stop_key", "link_lost", "restart_hold", "collision"):
        rig.link.latch(latch)
    assert rig.activate().success
    rig.state("active")
    assert ("clear_latch", (("collision", "link_lost", "restart_hold", "stop_key"),)) in rig.asked()


def test_a_bus_fault_clears_itself_and_until_then_ends_the_activation_with_the_board_s_word(rig):
    import fake_link

    rig.ready()
    rig.link.latch("bus_fault")
    rig.link.latch("stop_key")
    assert rig.activate().success
    rig.until(lambda: rig.states[-1]["message"] == fake_link.sentence("latched"))
    assert rig.states[-1]["state"] == "failed"
    assert ("clear_latch", (("stop_key",),)) in rig.asked() and rig.link.latches == {"bus_fault"}


def test_a_key_that_is_still_pressed_fails_the_activation_and_nothing_moves(rig):
    rig.ready()
    rig.link.latch("stop_key")
    rig.link.answer("clear_latch", "stop_key_held")
    assert rig.activate().success
    rig.until(lambda: rig.states[-1]["message"] == texts_de.sentence("stop_key_held"))
    assert rig.states[-1]["state"] == "failed" and "trajectory" not in [what for what, _ in rig.asked()]


@pytest.mark.parametrize("what", ["stop_key", "restart", "armlink_gone", "lost"])
@pytest.mark.parametrize("when", ["while it is judged", "while it glides", "after it"])
def test_what_ends_an_activation_wins_at_every_moment(rig, monkeypatch, what, when):
    """The board's word stands, whatever the thread of the activation finds out later."""
    from edubotics_robot.arm_bridge import driver

    rig.ready()
    judging, go_on = threading.Event(), threading.Event()
    if when == "while it is judged":
        monkeypatch.setattr(driver.node, "boot_home_floor_decision",
                            lambda pose: (judging.set(), go_on.wait(5)) and (True, 0.1))
    assert rig.activate().success
    if when == "while it is judged":
        assert judging.wait(5)
    elif when == "while it glides":
        rig.until(lambda: rig.bridge.readings.newest.state == "moving")
    else:
        rig.state("active")
    import fake_link

    if what == "stop_key":
        rig.link.latch(what)
        sentence = texts_de.sentence("stop_key")
    elif what == "restart":
        rig.link.restart(holding=True)
        sentence = texts_de.sentence("restart_hold")
    elif what == "armlink_gone":
        rig.link.die()
        sentence = fake_link.sentence("armlink_gone")
    else:
        rig.link.link_state("lost", "absent", "no_board")
        sentence = fake_link.sentence("no_board")
    if when == "while it glides":
        assert rig.link.travelled < 0.7, "it was still under way"
    sentence = ours.over(sentence)
    rig.until(lambda: rig.states[-1]["state"] == "failed" and rig.states[-1]["message"] == sentence)
    go_on.set()
    time.sleep(1.0 if when == "while it glides" else 0.6)            # the check of the arrival would have come by now
    assert (rig.states[-1]["state"], rig.states[-1]["message"]) == ("failed", sentence)
    if when == "while it is judged" and what != "lost":
        assert "trajectory" not in [asked for asked, _ in rig.asked()], "judged before the board stopped"


@pytest.mark.usefixtures("in_real_time")
def test_a_piece_on_the_way_home_takes_nothing_away_from_it(rig):
    from bridge_rig import message

    rig.ready()
    rig.activate()
    rig.until(lambda: rig.bridge.readings.newest.state == "moving")
    before = rig.asked()
    rig.server.rail.publish(message([(0.5, START)]))
    assert rig.state("active", 15)["message"] == agent().MSG_ACTIVE
    assert "trajectory" not in [what for what, _ in rig.asked()[len(before):]]


@pytest.mark.usefixtures("in_real_time")
def test_an_arm_that_is_let_go_during_the_glide_is_not_pulled_back(rig):
    from std_srvs.srv import SetBool

    rig.ready()
    rig.activate()
    rig.until(lambda: rig.bridge.readings.newest.state == "moving")
    assert rig.call(SetBool, "/v1/set_torque", data=False).success
    before = rig.asked("stop_on_path")
    assert rig.state("idle", 1), "nobody waits for an arm in the student's hand, and it is not at home"
    time.sleep(4.5)
    assert rig.asked("stop_on_path") == before and rig.bridge.readings.newest.state == "limp"


@pytest.mark.usefixtures("in_real_time")
def test_an_arm_nobody_reads_at_the_end_of_its_way_is_not_active(rig):
    rig.ready()
    rig.activate()
    rig.until(lambda: rig.bridge.readings.newest.state == "moving")
    rig.link.sampling = False
    assert rig.state("failed", 6)["message"] == agent().MSG_NO_JOINTS


def test_an_activation_that_breaks_says_so(rig, monkeypatch):
    from edubotics_robot.arm_bridge import driver

    rig.ready()
    monkeypatch.setattr(driver.node, "boot_home_floor_decision", lambda pose: 1 / 0)
    assert rig.activate().success
    assert rig.state("failed")["message"] == ours.ACTIVATION_FAILED_DE


@pytest.mark.parametrize("verdict", ["no_board", "app_too_old", "firmware_too_old", "leader_on_follower_bus"])
def test_without_a_follower_a_press_says_why(verdict):
    import fake_link

    with rig_of(verdict=verdict) as rig:
        time.sleep(0.3)
        answer = rig.activate()
        assert (answer.success, answer.message) == (False, fake_link.sentence(verdict))
        assert rig.states[-1]["state"] == "failed" and energised(rig) == []


def test_an_arm_that_gives_no_readings_is_not_moved(rig):
    rig.ready()
    rig.link.sampling = False
    time.sleep(0.7)
    before = rig.asked()
    answer = rig.activate()
    assert (answer.success, answer.message) == (False, agent().MSG_NO_JOINTS) and rig.asked() == before
    assert not rig.bridge.rail.claimed, "nobody else could move the arm any more"


def test_the_dead_connection_is_said_at_once_with_the_sentence_of_the_link(rig):
    rig.ready()
    rig.link.die()
    rig.state("failed")
    before, begun = rig.asked("stop_on_path"), time.monotonic()
    answer = rig.activate()
    assert (answer.success, answer.message) == (False, texts_de.sentence("armlink_gone"))
    assert time.monotonic() - begun < 0.5
    time.sleep(0.3)
    assert rig.asked("stop_on_path") == before, "a link that is gone is asked for nothing"
