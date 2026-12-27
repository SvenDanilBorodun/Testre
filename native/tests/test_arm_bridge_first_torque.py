# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Before the torque comes on, today's driver looks at every joint (spec C, C4-09, Appendix 2 T13; the check's finding B1).

``feetech_arm_node.main`` runs ``probe_bus`` at every start, milliseconds before the first torque-on. The board probes when IT
starts, so between two starts nobody looked at an arm hands had turned, and „Umgebung starten“ turned a joint back through
up to 176 degrees. Here the driver's own answer is the oracle, on spec B's simulated servos."""

from __future__ import annotations

from pathlib import Path
import sys
import time

import pytest

TOOLS = Path(__file__).resolve().parent / "tools"
sys.path.insert(0, str(TOOLS))
import product_path  # noqa: E402  (the app's roots)

sys.path.append(str(product_path.REPO / "native" / "devboard"))
from edubotics_boardproto import arm_spec_gen as spec  # noqa: E402
from edubotics_boardproto import texts_de  # noqa: E402
from edubotics_robot import texts_de as ours  # noqa: E402

pytestmark = pytest.mark.stack
START = [0.0, 0.9, 0.9, 0.0, 0.0, 0.3]
# (joint, tick): the check's four, the other two joints, both ends, the edge of the map, and joints that may come on.
TURNED = [(2, 50), (3, 100), (1, 300), (4, 100), (5, 3700), (6, 1500), (1, 3600), (4, 3800), (6, 3600), (2, 4080), (3, 4060)]
WELL = [(2, 2000), (1, 700), (6, 1700), (4, 3650), (2, 4050), (5, 2048)]


def ticks_of(position) -> list:
    return [spec.CENTER_TICK + round(angle / spec.RAD_PER_TICK) for angle in position]


def with_joint(joint: int, tick: int) -> list:
    position = list(START)
    position[joint - 1] = (tick - spec.CENTER_TICK) * spec.RAD_PER_TICK
    return position


class Today:
    """The driver's ``probe_bus`` on six simulated servos, as ``main`` calls it."""

    def __init__(self) -> None:
        from edubotics_devboard import driver_harness, feetech_sim

        clock = feetech_sim.SimClock()
        self._harness = driver_harness.DriverHarness(clock)
        self._arm = feetech_sim.v1_arm(present=ticks_of(START), clock=clock, gravity=False)
        self._bus = self._harness.open_bus(self._arm)

    def says(self, position) -> str:
        """``""``, or why the torque does not come on."""
        for servo, tick in zip(self._arm.servos, ticks_of(position)):
            servo.p += tick - servo.reading()
        may, message, _ = self._harness.probe(self._bus)
        assert may is not bool(message)
        return message


@pytest.fixture(autouse=True)
def the_shim():
    import bridge_rig  # noqa: F401  (before a test names a message)


@pytest.fixture(scope="module")
def today():
    return Today()


def rig_at(position, **how):
    from bridge_rig import Rig
    import fake_link

    return Rig(fake_link.FakeLink(position), **how)


def energised(rig) -> int:
    return sum(call.what == "energise" for call in list(rig.link.calls))


def turns(rig, position) -> None:
    """A hand turns the limp arm."""
    rig.link.on_its_thread(lambda: setattr(rig.link, "position", list(position)))


def test_the_look_is_the_driver_s_over_the_whole_map_of_every_joint(today):
    """4096 ticks and six joints, in steps no margin is a multiple of, and each border on both sides."""
    from edubotics_robot.arm_bridge import driver

    refused = 0
    for joint in range(1, 7):
        low, high = spec.WINDOWS[joint - 1]
        band, edge = spec.BOOT_POSITION_TOLERANCE_TICKS, spec.EDGE_REFUSE_MARGIN_TICKS
        borders = {near + step for near in (low - band, high + band, edge, 4095 - edge) for step in (-1, 0, 1)}
        for tick in sorted({*range(0, 4096, 37), *borders} & set(range(4096))):
            position = with_joint(joint, tick)
            wanted, found = today.says(position), driver.look(position)
            assert found.sentence_de == wanted, (joint, tick)
            assert found.code == ("ok" if not wanted else "edge_at_boot" if "Rand des" in wanted else "band"), (joint, tick)
            refused += bool(wanted)
    assert refused > 200


def test_a_reading_becomes_the_register_the_driver_reads(monkeypatch):
    """By the joint's own sign, and with the sign bit of a servo that was turned below zero."""
    from edubotics_robot.arm_bridge import driver

    assert "Gelenk steht bei -50 statt" in driver.look(with_joint(2, -50)).sentence_de
    seen: list = []
    monkeypatch.setattr(driver.node, "JOINT_SIGNS", (-1, 1, 1, 1, 1, 1))
    monkeypatch.setattr(driver.node.FeetechArmNode, "probe_bus", staticmethod(lambda bus: (seen.append(
        [bus.read_u16(sid, driver.node.fb.REG_PRESENT_POSITION) for sid in driver.node.SERVO_IDS]), (True, ""))[1]))
    assert driver.look(with_joint(1, 2148)).code == "ok"
    assert seen == [[1948, *ticks_of(START)[1:]]]


@pytest.mark.parametrize("joint, tick", TURNED)
@pytest.mark.parametrize("asked_by", ["the start", "a press", "the torque service"])
def test_a_joint_that_was_turned_too_far_gets_no_torque_whoever_asks(today, joint, tick, asked_by):
    from std_srvs.srv import SetBool

    position = with_joint(joint, tick)
    sentence = today.says(position)
    assert sentence and "von selbst weiter" in sentence
    with rig_at(position, asked_for=asked_by == "the start") as rig:
        rig.until(lambda: rig.bridge.readings.newest and rig.bridge.holds())
        if asked_by == "a press":
            answer = rig.activate()
            assert (answer.success, answer.message) == (False, sentence)
        elif asked_by == "the torque service":
            answer = rig.call(SetBool, "/v1/set_torque", data=True)
            assert (answer.success, answer.message) == (False, sentence)
        rig.until(lambda: rig.states[-1]["message"] == sentence and rig.states[-1]["state"] == "failed")
        rig.row(follower_message=sentence, torqued=False)
        time.sleep(0.3)
        assert energised(rig) == 0 and rig.bridge.readings.newest.state == "limp"


@pytest.mark.parametrize("joint, tick", WELL)
def test_a_joint_that_only_lies_outside_its_window_comes_on_as_today(today, joint, tick):
    position = with_joint(joint, tick)
    assert today.says(position) == ""
    with rig_at(position) as rig:
        rig.ready()


def test_it_goes_on_by_itself_once_a_hand_turned_the_joint_back(today, monkeypatch):
    """As the sentence says, and as ``main`` does it: another look every five seconds, for as long as it takes."""
    from edubotics_robot.arm_bridge import torque

    assert torque.LOOK_AGAIN_S == 5.0
    monkeypatch.setattr(torque, "LOOK_AGAIN_S", 0.4)
    with rig_at(with_joint(2, 50)) as rig:
        looks: list = []
        whole = torque.driver.look
        monkeypatch.setattr(torque.driver, "look", lambda position: looks.append(time.monotonic()) or whole(position))
        rig.until(lambda: len(looks) >= 6)
        assert energised(rig) == 0 and all(b - a >= 0.38 for a, b in zip(looks, looks[1:])), "more often than a hand needs"
        turns(rig, START)
        rig.ready()
        rig.until(lambda: rig.states[-1]["state"] == "idle" and rig.states[-1]["message"] == ours.ARM_IS_STIFF_DE)
        rig.row(follower_code="ok", follower_message="", torqued=True)


def test_after_a_refused_press_the_refusal_goes_with_the_joint_and_the_arm_stays_limp(monkeypatch):
    """Nobody asked for the torque any more: the pair came back by itself, and only the press could bring it."""
    from edubotics_robot.arm_bridge import torque

    monkeypatch.setattr(torque, "LOOK_AGAIN_S", 0.3)
    with rig_at(with_joint(3, 100), asked_for=False) as rig:
        rig.until(lambda: rig.bridge.readings.newest and rig.bridge.holds())
        assert not rig.activate().success
        turns(rig, START)
        rig.row(follower_code="ok", follower_message="", torqued=False)
        assert rig.state("idle")["message"] == ours.ARM_IS_LIMP_DE and energised(rig) == 0
        assert rig.activate().success and rig.state("active")


def test_every_try_has_a_look_of_its_own_on_a_reading_that_came_after_it(monkeypatch):
    """The driver's three tries are a second apart, and a hand needs less. The first one is refused for another reason."""
    from edubotics_robot.arm_bridge import torque

    judged: list = []
    whole = torque.driver.look
    monkeypatch.setattr(torque.driver, "look", lambda position: judged.append(tuple(position)) or whole(position))
    with rig_at(START) as rig:
        rig.link.answer("energise", "read")
        rig.until(lambda: energised(rig) == 1)
        turns(rig, with_joint(2, 50))
        rig.until(lambda: rig.states[-1]["message"].startswith("[FEHLER] Servo 2"))
        assert energised(rig) == 1 and judged[-1][1] == pytest.approx(with_joint(2, 50)[1])


def test_the_reading_that_is_judged_is_younger_than_the_question():
    """A joint that was right half a second ago says nothing: no reading, no torque."""
    from edubotics_robot import texts_de
    from std_srvs.srv import SetBool

    with rig_at(START, asked_for=False) as rig:
        rig.until(lambda: rig.bridge.readings.newest and rig.bridge.holds())
        rig.link.on_its_thread(lambda: setattr(rig.link, "sampling", False))
        answer = rig.call(SetBool, "/v1/set_torque", data=True)
        assert (answer.success, answer.message) == (False, texts_de.STATION_SILENT_DE), "half a second is no fault: he presses again"
        assert rig.bridge.power.refusal.code == "no_readings" and energised(rig) == 0, "the card has the arm's own reason until it is seen"


def test_the_start_does_not_go_by_what_it_saw_before():
    """The arm was well when it was seen last, and nobody has seen it since. ``tick`` by hand: nothing else runs."""
    with rig_at(START, spins=False) as rig:
        rig.until(lambda: rig.bridge.readings.newest)
        rig.bridge.heartbeat.beat()                  # nothing else beats here
        rig.until(lambda: rig.bridge.holds() and not rig.bridge.readings.learns)
        rig.link.on_its_thread(lambda: setattr(rig.link, "sampling", False))
        time.sleep(0.1)
        rig.bridge.power.tick()
        assert energised(rig) == 0 and rig.bridge.power.refusal is not None


def test_the_torque_follows_its_look_within_moments():
    """How far a hand comes in between is what no look on this side can see; the board's own can (its package has it)."""
    from edubotics_robot.arm_bridge import torque

    seen: list = []
    whole = torque.driver.look
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(torque.driver, "look", lambda position: (whole(position), seen.append(time.monotonic()))[0])
        with rig_at(START) as rig:
            rig.ready()
            asked = next(call.at for call in rig.link.calls if call.what == "energise")
            assert 0 <= asked - seen[-1] < 0.25 and asked - rig.bridge.readings.newest.arrival_s < 1.0


# ── what „the first“ is ──────────────────────────────────────────────────────────────────────────────────────

def lost_its_power(rig, how: str) -> None:
    """Each leaves a limp arm that no student let go of, while hands turn it."""
    link = rig.link

    def twelve_volts() -> None:
        link.sampling = False
    if how == "the board restarted":
        link.restart(holding=False)
    elif how in ("the 12 V went and came back", "a servo was silent"):
        link.on_its_thread(twelve_volts)
        time.sleep(1.2)
        link.on_its_thread(lambda: (setattr(link, "state", "limp"), setattr(link, "sampling", True)))
    else:
        link.latch({"a servo lost its power": "servo_torque_lost", "five minutes without the app": "idle_torque_off"}[how])
        link.on_its_thread(lambda: setattr(link, "state", "limp"))
    turns(rig, with_joint(2, 50))
    rig.until(lambda: rig.bridge.readings.newest.state == "limp" and rig.bridge.readings.newest.position[1] < -3)


@pytest.mark.parametrize("how", ["the board restarted", "the 12 V went and came back", "a servo was silent",
                                 "a servo lost its power", "five minutes without the app"])
def test_an_arm_that_lost_its_power_by_itself_is_looked_at_again(today, how, monkeypatch):
    """Today that needs „Umgebung starten“ once more, and a start looks."""
    from bridge_rig import hurries

    hurries(monkeypatch)
    sentence = today.says(with_joint(2, 50))
    with rig_at(START) as rig:
        rig.ready()
        lost_its_power(rig, how)
        time.sleep(0.3)
        assert energised(rig) == 1, "nobody asked"
        answer = rig.activate()
        assert (answer.success, answer.message, energised(rig)) == (False, sentence, 1)
        turns(rig, START)
        time.sleep(0.05)
        assert rig.activate().success and rig.state("active")


@pytest.mark.parametrize("how", ["the board restarted", "the 12 V went and came back"])
def test_hand_guiding_is_over_when_the_supply_or_the_board_was_gone(today, how):
    """Today neither comes back without a new start: the reading fault stops the driver, and it says so. What a hand did
    meanwhile nobody saw."""
    from std_srvs.srv import SetBool

    with rig_at(START) as rig:
        rig.ready()
        assert rig.call(SetBool, "/v1/set_torque", data=False).success
        lost_its_power(rig, how)
        time.sleep(0.1)
        answer = rig.call(SetBool, "/v1/set_torque", data=True)
        assert (answer.success, answer.message, energised(rig)) == (False, today.says(with_joint(2, 50)), 1)


def test_hand_guiding_is_over_with_the_next_torque_on():
    """„Off“, „on“, and then the arm loses its power for a moment: nobody let go of it this time."""
    from std_srvs.srv import SetBool

    with rig_at(START) as rig:
        rig.ready()
        assert rig.call(SetBool, "/v1/set_torque", data=False).success
        assert rig.call(SetBool, "/v1/set_torque", data=True).success
        rig.until(lambda: rig.bridge.readings.newest.torqued)
        rig.link.on_its_thread(lambda: setattr(rig.link, "state", "limp"))
        turns(rig, with_joint(2, 50))
        rig.until(lambda: rig.bridge.readings.newest.position[1] < -3)
        assert not rig.activate().success and energised(rig) == 2


def test_an_arm_that_hangs_by_some_of_its_servos_is_looked_at():
    """„Held“ is an arm whose six servos are under power. One that lost it may stand anywhere."""
    from std_srvs.srv import SetBool

    with rig_at(START) as rig:
        rig.ready()
        rig.link.on_its_thread(lambda: (setattr(rig.link, "one_lost_its_power", True),
                                        setattr(rig.link, "position", with_joint(2, 50))))
        rig.until(lambda: not rig.bridge.readings.newest.torqued)
        assert not rig.call(SetBool, "/v1/set_torque", data=True).success and energised(rig) == 1


def test_an_arm_that_was_held_at_the_start_does_not_come_on_by_itself_later():
    from bridge_rig import Rig
    import fake_link

    with Rig(fake_link.FakeLink(START, state="hold")) as rig:
        rig.until(lambda: not rig.bridge.power.by_itself)
        rig.link.on_its_thread(lambda: setattr(rig.link, "state", "limp"))
        time.sleep(1.2)
        assert energised(rig) == 0


def test_after_hand_guiding_nobody_looks_as_today():
    """Today's ``set_torque`` holds the edge alone against a joint, and that is the board's. The owner kept it so
    (2026-12-24)."""
    from std_srvs.srv import SetBool

    with rig_at(START) as rig:
        rig.ready()
        assert rig.call(SetBool, "/v1/set_torque", data=False).success
        turns(rig, with_joint(1, 300))
        rig.until(lambda: rig.bridge.readings.newest.position[0] < -2)
        assert rig.call(SetBool, "/v1/set_torque", data=True).success and energised(rig) == 2


def test_an_off_before_the_first_torque_is_no_hand_guiding():
    """The arm was never under power, so nobody has looked at it yet."""
    from std_srvs.srv import SetBool

    with rig_at(with_joint(2, 50)) as rig:
        rig.until(lambda: rig.states[-1]["state"] == "failed")
        assert rig.call(SetBool, "/v1/set_torque", data=False).success
        assert not rig.call(SetBool, "/v1/set_torque", data=True).success and energised(rig) == 0


def test_an_arm_that_is_held_is_not_looked_at():
    """It stands under power, however far a joint is out: letting go of it would be the harm (the driver's „never judge an
    already-torqued arm“)."""
    from std_srvs.srv import SetBool

    from bridge_rig import Rig
    import fake_link

    link = fake_link.FakeLink(with_joint(2, 50), state="hold")
    with Rig(link) as rig:
        rig.until(lambda: rig.bridge.readings.newest and rig.bridge.holds())
        time.sleep(0.4)
        assert energised(rig) == 0, "held since the environment before: it stays as it is"
        assert rig.call(SetBool, "/v1/set_torque", data=True).success


# ── against spec B's own board ───────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("joint, tick", [(2, 50), (3, 100), (1, 300), (4, 100), (5, 3700), (6, 1500), (2, 4080)])
def test_the_real_board_moves_nothing(today, joint, tick):
    """The board found its arm well; then a hand turns one joint, and „Umgebung starten“ comes."""
    from board_rig import Board
    from bridge_rig import Rig
    from edubotics_robot.arm_bridge.link_adapter import LinkAdapter

    board = Board(START)
    with board.held():
        servo = board.arm.servos[joint - 1]
        servo.p += tick - servo.reading()
        stood = [each.p for each in board.arm.servos]
    adapter = LinkAdapter.from_connection(board.connection)
    adapter.close = board.close
    with Rig(adapter) as rig:
        sentence = today.says(with_joint(joint, tick))
        rig.until(lambda: rig.states and rig.states[-1]["message"] == sentence)
        assert (answer := rig.activate()).message == sentence and not answer.success
        time.sleep(0.5)
        with board.held():
            assert [servo.output() for servo in board.arm.servos] == [False] * 6
            assert [abs(each.p - was) < 3 for each, was in zip(board.arm.servos, stood)] == [True] * 6
        if (joint, tick) == (2, 50):
            with board.held():
                servo.p += ticks_of(START)[1] - servo.reading()
            rig.until(lambda: rig.bridge.readings.newest.torqued, 8)
            rig.state("idle")


def test_an_answer_that_is_lost_is_read_from_the_arm():
    """On the board's side the torque came on, and all its answers got lost: two seconds later a reading decides."""
    from board_rig import Board
    from bridge_rig import Rig
    from edubotics_robot.arm_bridge.link_adapter import LinkAdapter

    board = Board(START)
    board.lose("energise")
    adapter = LinkAdapter.from_connection(board.connection)
    adapter.close = board.close
    with Rig(adapter) as rig:
        rig.until(lambda: rig.bridge.power.refusal is None and not rig.bridge.power.by_itself, 6)
        assert rig.states[-1]["state"] == "idle" and rig.activate().success


def test_the_sentence_of_a_turned_joint_is_the_one_spec_b_has(today):
    """The same words, whether the board says it at its own start or the bridge at the environment's."""
    low, high = spec.WINDOWS[1]
    assert today.says(with_joint(2, 50)) == texts_de.sentence("band", sid=2, present=50, lo_exp=low, hi_exp=high)
    assert today.says(with_joint(2, 4080)) == texts_de.sentence("edge_at_boot", offenders=[[2, 4080]])


@pytest.mark.parametrize("versions, resolution", [({}, {}), ({1: (3, 9)}, {}), ({}, {3: 3}), ({4: (3, 11)}, {2: 0, 3: 2})])
def test_what_is_no_reason_is_said_in_the_driver_s_words(versions, resolution):
    """``probe_bus`` prints them behind its last check and goes on; the board has read both registers, and said nothing. What a
    student is told to do about it is spec B's: no school has the provisioning tool."""
    from edubotics_armlink import client
    from edubotics_proc import board_finding
    from edubotics_robot.arm_bridge import driver

    ids = list(driver.node.SERVO_IDS)
    firmware = {sid: versions.get(sid, (3, 10)) for sid in ids}
    servos = tuple({"id": sid, "present": True, "fw_major": firmware[sid][0], "fw_minor": firmware[sid][1],
                    "angular_resolution": resolution.get(sid, 1)} for sid in ids)
    found = board_finding.of(client.FirmwareInfo(client.Result(True, "ok"), probe_code=200, servos=servos))
    wanted = [note for note in (driver.node.angular_resolution_note(sorted(resolution.items())),
                                *driver.node.firmware_fingerprint_notes(firmware)) if note]
    said, today = ([note.partition("startet trotzdem")[0] for note in sorted(notes)] for notes in (found.notes_de, wanted))
    assert found.code == "ok" and said == today and bool(wanted) is bool(versions or resolution)


def test_nobody_else_switches_the_arm_on():
    """One place asks the board for torque, so one place looks."""
    import ast

    bridge = product_path.REPO / "native" / "engine" / "edubotics_robot" / "arm_bridge"
    calls = [(path.name, node.lineno) for path in bridge.glob("*.py") for node in ast.walk(ast.parse(path.read_text("utf-8")))
             if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "energise"
             and "_client" not in ast.unparse(node.func)]
    assert len(calls) == 1 and calls[0][0] == "torque.py", calls
