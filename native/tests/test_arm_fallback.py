# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The station's own short word with the arm: what a look finds, and the last way to let go of an arm whose robot tier is
dead (spec C, C4-09, acceptances 11 and 16; seam §1; owner R7)."""

from __future__ import annotations

import multiprocessing
from pathlib import Path
import sys
import threading
import time
from types import SimpleNamespace

import pytest

NATIVE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(NATIVE / "tests" / "tools"))
import product_path  # noqa: E402,F401  (the app's roots)
from edubotics_armlink import client  # noqa: E402
from edubotics_boardproto import _generated as wire  # noqa: E402
from edubotics_boardproto import codes, texts_de  # noqa: E402
import edubotics_sources  # noqa: E402
from edubotics_proc import board_finding  # noqa: E402
from edubotics_station import arm_fallback, armlink_adapter  # noqa: E402

pytestmark = pytest.mark.stack
HOME = (0.0, 0.64, 0.64, 0.0, 0.0, 0.9)
LYING_BACK = (0.0, 0.0, 1.6, -0.8, 0.0, 0.9)
OK = client.Result(True, "ok")


class Client:
    """Spec B's client for a session whose arm link says what a test wrote down."""

    made: list = []

    def __init__(self, connection, on_follower, on_link_state, on_health, on_event) -> None:
        self.connection, self.on_follower, self.on_link_state, self.on_health = connection, on_follower, on_link_state, on_health
        self.on_event = on_event
        self.asked: list = []
        self.gone = False
        Client.made.append(self)

    states: list = [("ok", "absent", "ok")]
    events: tuple = ()
    info = client.FirmwareInfo(OK, fw_version="1.2.3", probe_code=200, servos=())
    connects = OK
    pose = HOME
    torque_mask = 0
    servos_say = (0,) * 6                        # each servo's own Torque_Enable; ``None``: nobody has read it yet

    def connect(self, timeout_s):
        self.asked.append("connect")
        for state in self.states:
            self.on_link_state(*state)
        for event in self.events:
            self.on_event(event)
        self._over = threading.Event()
        threading.Thread(target=self._read, daemon=True).start()
        return self.connects

    def _read(self) -> None:
        while not self._over.wait(0.01):
            now = int(time.monotonic() * 1e6)
            if self.pose is not None:
                self.on_follower(SimpleNamespace(q_rad=self.pose, torque_mask=self.torque_mask, board_us=now, boot_id=1))
            self.on_health(SimpleNamespace(board_us=now, bus_missed=0, bus_corrupt=0, cycle_overruns=0, servos=[
                {"torque_enable": on or 0, "age_cycles": 0xFFFF if on is None else 1} for on in self.servos_say]))

    def firmware_info(self):
        self.asked.append("firmware_info")
        return self.info

    def torque_off(self):
        self.asked.append("torque_off")
        return OK

    def shutdown(self):
        self.asked.append("shutdown")
        self._over.set()
        return OK

    def close(self):
        self.asked.append("close")
        self.connection.close()


@pytest.fixture
def scripted(monkeypatch):
    """``scripted(**what)``: the next sessions are with such an arm link; the clients that were made."""
    monkeypatch.setattr(Client, "made", [])
    monkeypatch.setattr(arm_fallback.ArmLinkClient, "from_connection", Client)

    def script(**what):
        for name, value in what.items():
            monkeypatch.setattr(Client, name, value)
        return Client.made
    return script


def look():
    ours, theirs = multiprocessing.Pipe(duplex=True)
    try:
        return armlink_adapter.ArmLink().look(ours)
    finally:
        theirs.close()


# ── a look ───────────────────────────────────────────────────────────────────────────────────────────────────

def test_a_look_finds_a_follower_and_its_firmware(scripted):
    made = scripted()
    verdict = look()
    assert (verdict.follower_code, verdict.follower_message, verdict.follower_state) == ("ok", "", "ok")
    assert (verdict.leader_code, verdict.leader_message, verdict.leader_state) == ("leader_absent", "", "absent")
    assert (verdict.firmware_version, verdict.firmware_protocol) == ("1.2.3", wire.BP_PROTOCOL_VERSION)
    assert made[0].asked == ["connect", "firmware_info", "shutdown", "close"]


@pytest.mark.parametrize("mac, board", [(bytes.fromhex("02000000000a"), "02000000000a"), (bytes(6), None), (None, None)],
                         ids=["a number", "only zeros", "none"])
def test_a_look_says_which_board_it_saw(scripted, mac, board):
    """The page's word about the calibration is this arm's (D-20261224-notice-another-arm)."""
    scripted(info=client.FirmwareInfo(OK, fw_version="1.2.3", probe_code=0, servos=(), mac=mac))
    assert look().board == board


@pytest.mark.parametrize("pose, torque_mask, servos_say, torqued", [
    (HOME, 0, (0,) * 6, False), (HOME, 0x3F, (1,) * 6, True), (HOME, 0b100, (0, 0, 1, 0, 0, 0), True), (None, 0, (0,) * 6, None),
    (HOME, 0, (1,) * 6, True), (HOME, 0, (0, 0, 0, 0, 0, 1), True), (HOME, 0, (0, 0, 0, 0, 0, None), None)])
def test_a_look_measures_whether_the_arm_is_under_power(scripted, monkeypatch, pose, torque_mask, servos_say, torqued):
    """Said after the board let go of it, or to a station that came back from a crash. One servo that holds is a held arm, also
    when the board does not know of it; an arm nobody can read, or whose servos nobody has read, is one nobody knows."""
    monkeypatch.setattr(arm_fallback, "READING_S", 0.3)
    scripted(pose=pose, torque_mask=torque_mask, servos_say=servos_say)
    assert look().torqued is torqued


def test_a_look_finds_both_arms(scripted):
    scripted(states=[("connecting", "absent", "ok"), ("ok", "ok", "ok")])
    assert (look().leader_code, look().leader_state) == ("ok", "ok")


@pytest.mark.parametrize("code", ["no_board", "app_too_old", "firmware_too_old", "arm_spec_missing", "schema_mismatch",
                                  "leader_on_follower_bus", "board_bus_silent"])
def test_a_follower_that_is_not_there_is_said_in_spec_b_s_words(scripted, code):
    made = scripted(states=[("absent", "absent", code)])
    verdict = look()
    assert (verdict.follower_code, verdict.follower_message) == (code, texts_de.sentence(code))
    assert verdict.follower_message and "firmware_info" not in made[0].asked


def test_a_leader_that_is_wrong_is_no_reason_to_stay_down(scripted):
    scripted(states=[("ok", "lost", "leader_lost")])
    verdict = look()
    assert (verdict.follower_code, verdict.leader_code) == ("ok", "leader_lost")
    assert verdict.leader_message == texts_de.sentence("leader_lost")


def test_a_leader_with_a_servo_that_is_silent_is_named(scripted):
    """The arm link says it in an event behind the link state."""
    scripted(states=[("ok", "absent", "ok")], events=[SimpleNamespace(code="leader_fingerprint", sentence_de="Servo 13 …")])
    verdict = look()
    assert (verdict.follower_code, verdict.leader_code, verdict.leader_state, verdict.leader_message) == (
        "ok", "leader_fingerprint", "absent", "Servo 13 …")


def servos(finding: str) -> tuple:
    value = codes.BY_NAME[finding].value
    return tuple({"id": sid, "present": sid != 3 or finding != "missing", "model": 777, "fp_code": value if sid == 3 else 200,
                  "fp_register": 9, "fp_read": 100, "fp_expected": 200} for sid in range(1, 7))


@pytest.mark.parametrize("finding", [code.name for code in codes.CODES if 201 <= code.value <= 219])
def test_what_the_board_found_on_its_servos_keeps_a_start_down_unless_it_heals(scripted, finding):
    value = codes.BY_NAME[finding].value
    scripted(info=client.FirmwareInfo(OK, fw_version="1.2.3", probe_code=value, servos=servos(finding)))
    verdict = look()
    if finding in ("band", "edge_at_boot"):
        assert (verdict.follower_code, verdict.follower_message) == ("ok", ""), "a hand turns the joint, the app goes on"
    else:
        assert verdict.follower_code == finding
        assert verdict.follower_message and "[]" not in verdict.follower_message
        assert finding != "missing" or "[3]" in verdict.follower_message
    assert verdict.firmware_version == "1.2.3"


@pytest.mark.parametrize("value, code", [(0, "ok"), (250, "provision_fault")])
def test_a_board_that_still_probes_may_start_and_a_finding_of_tomorrow_may_not(scripted, value, code):
    scripted(info=client.FirmwareInfo(OK, fw_version="1.2.3", probe_code=value, servos=()))
    assert look().follower_code == code


@pytest.mark.parametrize("what", [{"connects": client.Result(False, "busy")}, {"states": []},
                                  {"info": client.FirmwareInfo(client.Result(False, "busy"))}])
def test_a_look_without_an_answer_raises_and_ends_its_session(scripted, monkeypatch, what):
    monkeypatch.setattr(arm_fallback, "FIRST_STATE_S", 0.1)
    made = scripted(**what)
    with pytest.raises(ConnectionError):
        look()
    assert made[0].asked[-2:] == ["shutdown", "close"]


# ── the last way ─────────────────────────────────────────────────────────────────────────────────────────────

def fallback(tier: bool = False) -> tuple:
    started: list = []
    return arm_fallback.Fallback(started.append, lambda: tier), started


def test_beside_a_robot_tier_it_starts_nothing(scripted):
    made = scripted()
    arm, started = fallback(tier=True)
    with pytest.raises(arm_fallback.TierHasTheArm):
        arm.__enter__()
    assert started == made == []


@pytest.mark.parametrize("pose, falls", [(HOME, "forward"), (LYING_BACK, "back"), ((0.0, 9.9, 0.0, 0.0, 0.0, 0.0), None),
                                         (None, "unknown")])
def test_it_says_where_the_arm_falls_and_lets_go_only_when_told(scripted, pose, falls):
    made = scripted(pose=pose)
    arm, started = fallback()
    with arm:
        geometry = edubotics_sources.load(edubotics_sources.DRIVER_GEOMETRY)
        assert arm.falls() == (falls or geometry.limp_fall_direction(pose[:5]))
        assert "torque_off" not in made[0].asked
    assert made[0].asked == ["connect", "shutdown", "close"] and len(started) == 1
    with arm:
        assert arm.let_go().ok
    assert made[1].asked == ["connect", "torque_off", "shutdown", "close"]
    assert len(started) == 2, "an arm link of its own each time"


def test_whatever_goes_wrong_ends_the_session(scripted):
    made = scripted()
    arm, _ = fallback()
    with pytest.raises(LookupError):
        with arm:
            raise LookupError("the page is gone")
    assert made[0].asked[-2:] == ["shutdown", "close"]


@pytest.mark.parametrize("stiff", [False, True])
@pytest.mark.parametrize("lies", [False, True])
def test_on_the_real_board_a_look_goes_by_the_servos_and_not_by_state(monkeypatch, stiff, lies):
    """Another program had switched them on, and its data line was moved over to the board. The board finds them by itself; a look goes by
    the servos also beside a STATE that says 0."""
    from board_rig import Board, state_says_limp

    if lies:
        state_says_limp(monkeypatch)
    board = Board(HOME)
    if stiff:
        board.behind_its_back()
    try:
        with arm_fallback.Session(board.connection) as session:
            assert session.powered() is stiff
            assert not lies or session.reading().torque_mask == 0
    finally:
        board.close()


def test_on_the_real_board_the_arm_stays_up_until_it_is_let_go_of():
    """Spec B's own arm link and board, an arm that stands under power as a dead robot tier left it."""
    from board_rig import Board

    board = Board(HOME, torque=True)
    kept = board.connection
    try:
        with arm_fallback.Session(kept) as session:
            info = session.firmware()
            assert info.result.ok and codes.BY_VALUE[info.probe_code].name == "ok"
            assert board_finding.of(info) == board_finding.Finding(board="020000000001"), "read from the board's own six servos"
            reading = session.reading()
            assert reading.q_rad == pytest.approx(HOME, abs=0.02) and reading.torque_mask == 0x3F
            time.sleep(0.3)
            assert all(servo.output() for servo in board.arm.servos), "a look lets go of nothing"
            assert session.torque_off().ok
            time.sleep(0.1)
            assert not any(servo.output() for servo in board.arm.servos)
        end = time.monotonic() + 10
        while board.ended is None:
            assert time.monotonic() < end
            time.sleep(0.01)
        assert board.ended == 0
    finally:
        board.close()
