# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The station's children, really started and really killed (spec C, C4-08a acceptance 6; Appendix 4 B1 to B1.4, B2).

The supervisor is the product's; the children are ``tools/station_children.py``'s real processes on its real pipes, and
every order is read from what they wrote themselves.
"""

from __future__ import annotations

from concurrent.futures import Future
import os
from pathlib import Path
import socket
import sys
import threading
import time
import types

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import capture_rig  # noqa: E402
import fake_pc  # noqa: E402
from hostile import entry  # noqa: E402
import reads  # noqa: E402
import station_children  # noqa: E402
import station_rig  # noqa: E402
from station_rig import WITHIN_S, Place, Rig, order_of  # noqa: E402
from test_robot_tier_boot import product_python  # noqa: E402,F401
from edubotics_capture import roles  # noqa: E402  (fake_pc put native/capture on the path)
from edubotics_proc import ingest_handshake, internal_zone  # noqa: E402
from edubotics_station import (  # noqa: E402
    arm_watch, kit_state, policy, ports, robot_env, school_proxy, supervisor, texts_de)

pytestmark = pytest.mark.stack


def test_a_start_is_arm_link_tier_bridge_and_a_stop_the_reverse(tmp_path, record_property):
    """The order of the two starts is ``test_the_arm_link_is_started_before_the_tier``'s. The arm link ends because its
    one client is gone (seam §1), so its end lies beside the bridge's, both after the recorder's."""
    with Rig(tmp_path, robot={"finalizes_s": 0.5}) as rig:
        rig.stage.wait_for("arm-link", "exits")                       # the look at the start of the app
        before = len(rig.stage.journal())
        started = time.monotonic()
        rig.up()
        record_property("start_s", round(time.monotonic() - started, 3))
        rig.stage.wait_for("capture", "bridge_start")
        start = order_of(rig.stage.journal()[before:], ("hops", "open"), ("robot", "starts"), ("robot", "ready"),
                         ("hops", "ready"), ("capture", "bridge_start"))
        assert start[:3] == [("hops", "open"), ("robot", "starts"), ("robot", "ready")]
        assert start[3:] == [("hops", "ready"), ("capture", "bridge_start")]
        assert rig.ask("stop") == (supervisor.STOPPED, "")
        rig.stage.wait_for("capture", "bridge_stop")
        rig.stage.wait_for("arm-link", "exits", 2)
        assert order_of(rig.stage.journal(), ("robot", "told"), ("robot", "finalized"), ("hops", "close"),
                        ("capture", "bridge_stop")) == [
            ("robot", "told"), ("robot", "finalized"), ("hops", "close"), ("capture", "bridge_stop")]
        finalized = rig.stage.journal("robot", "finalized")[-1]
        assert finalized["link_gone"] is False and rig.stage.journal("arm-link", "client gone")[-1]["at"] > finalized["at"]
        assert rig.stage.journal("robot", "told")[-1]["event"] == {"event": "shutdown"}
        rig.wait_for(supervisor.DOWN)
        assert rig.alive() == 1, "the capture process alone lives on"


def test_the_arm_link_is_started_before_the_tier(tmp_path, monkeypatch):
    """Two Pythons start side by side, so the order is read from the start site, not from who was faster."""
    order = []
    spawned = supervisor.spawn.spawn_child

    def noted(argv, **how):
        order.append(argv[5])
        return spawned(argv, **how)
    monkeypatch.setattr(supervisor.spawn, "spawn_child", noted)
    with Rig(tmp_path) as rig:
        rig.up()
        assert order == ["capture", "arm-link", "arm-link", "robot", "sandbox"]


def test_the_secrets_are_on_stdin_and_new_for_every_tier(tmp_path):
    hops = station_rig.Hops(station_children.Stage(tmp_path / "stage"))
    with Rig(tmp_path, hops=hops) as rig:
        rig.up()
        assert rig.ask("stop").outcome == supervisor.STOPPED
        rig.up()
        ready = rig.stage.wait_for("robot", "ready", 2)
        bridges = rig.stage.wait_for("capture", "bridge_start", 2)
        secrets = [entry["secret"] for entry in ready] + [entry["preamble"] for entry in ready]
        assert len(set(secrets)) == 4 and all(internal_zone.SECRET_PATTERN.fullmatch(secret) for secret in secrets)
        assert hops.secrets == secrets[:2] and [entry["preamble"] for entry in bridges] == secrets[2:]
        for entry in rig.stage.journal(None, "starts"):
            assert not [secret for secret in secrets if secret in str(entry["argv"]) + str(entry["environment"])]
        logs = "".join(path.read_text("utf-8") for path in (tmp_path / "logs").iterdir())
        assert not [secret for secret in secrets if secret in logs]


def test_capture_follows_a_respawned_robot_tier(tmp_path):
    """Acceptance 6: the second ``bridge_start`` carries the NEW ingest port and preamble; and between the two the capture
    process was told to stop, since the old port is free for any account of the PC."""
    with Rig(tmp_path) as rig:
        rig.up()
        rig.stage.wait_for("capture", "bridge_start")
        rig.kill("robot")
        bridges = rig.stage.wait_for("capture", "bridge_start", 2)
        ready = rig.stage.journal("robot", "ready")
        assert [(entry["ingest_port"], entry["preamble"]) for entry in bridges] == [
            (entry["ingest_port"], entry["preamble"]) for entry in ready]
        assert bridges[0]["ingest_port"] != bridges[1]["ingest_port"] and bridges[0]["preamble"] != bridges[1]["preamble"]
        assert {name: bridges[1][name] for name in ("roles", "used", "profile")} == rig.place.kit
        assert order_of(rig.stage.journal(), ("capture", "bridge_start"), ("capture", "bridge_stop")) == [
            ("capture", "bridge_start"), ("capture", "bridge_stop"), ("capture", "bridge_start")]


@pytest.mark.parametrize("who", ["robot", "arm-link"])
def test_the_pair_is_restarted_together_with_a_new_pipe(tmp_path, who, record_property):
    """Also a dead arm link takes the tier along, through its own orderly end: it may be recording."""
    with Rig(tmp_path, robot={"finalizes_s": 0.3}) as rig:
        rig.up()
        first = [rig.stage.journal(child, "starts")[-1]["pid"] for child in ("arm-link", "robot")]
        killed = time.monotonic()
        rig.kill(who)
        rig.wait_for(supervisor.WAITING)
        assert rig.stage.journal("robot", "finalized") == [] if who == "robot" else [
            entry for entry in rig.stage.journal("robot", "finalized") if entry["link_gone"]]
        rig.wait_for(supervisor.UP)
        record_property("back_s", round(time.monotonic() - killed, 3))
        assert time.monotonic() - killed > supervisor.RESPAWN_S
        rig.stage.wait_for("arm-link", "starts", 3)
        second = [rig.stage.journal(child, "starts")[-1]["pid"] for child in ("arm-link", "robot")]
        assert not set(first) & set(second)
        assert all(rig.processes[pid].poll() is not None for pid in first)
        assert rig.log().count(texts_de.PHASES_DE["ending", "waiting"]) == 1


@pytest.mark.parametrize("code", [5, 70])
def test_every_exit_code_is_answered_with_a_new_pair(tmp_path, code):
    """5: its internal port is gone and it ended itself; 70: the sensor supervisor's hard exit (R13)."""
    with Rig(tmp_path, robot={"exit_after_s": 0.3, "exit_code": code}) as rig:
        rig.up()
        rig.stage.order(robot={})
        rig.stage.wait_for("robot", "ready", 2)
        rig.wait_for(supervisor.UP)


def test_the_survivor_of_a_pair_sees_the_others_death_within_a_second(tmp_path, record_property):
    """Seam §1: with the station's own copies of the pipe still open neither would ever hear of the other's end."""
    with Rig(tmp_path, robot={"only_watches": True}) as rig:
        rig.supervisor.ask("start")
        rig.stage.wait_for("robot", "watches")
        killed = time.monotonic()
        rig.kill("arm-link")
        (gone,) = rig.stage.wait_for("robot", "peer gone", within_s=5)
        record_property("seen_s", round(gone["at"] - killed, 4))
        assert gone["at"] - killed < 1.0


def test_a_sidecar_that_is_there_before_the_tier_is_ready(tmp_path):
    """Its ``port`` came 0.33 s after the start, the tier's ``ready`` 2.31 s: both reach the hops, in that order, and
    after the opening of this tier's (KNOWN-ISSUES, C4-05c)."""
    with Rig(tmp_path, robot={"ready_after_s": 0.3}) as rig:
        rig.up()
        assert order_of(rig.stage.journal("hops"), ("hops", "open"), ("hops", "port"), ("hops", "ready"), ("hops", "close")
                        ) == [("hops", "open"), ("hops", "port"), ("hops", "ready")]


def test_three_tiers_that_die_at_once_are_the_end_of_it(tmp_path):
    """Acceptance 5, with processes: the click is answered, one German line is said, and nothing is left running."""
    with Rig(tmp_path, robot={"ready": False, "exit_code": 1}) as rig:
        answer = rig.ask("start")
        assert answer.outcome == supervisor.CRASHED
        rig.wait_for(supervisor.DOWN)
        assert len(rig.stage.journal("robot", "starts")) == 3 and rig.alive() == 1
        assert rig.log().count("[FEHLER] " + texts_de.TIER_KEEPS_ENDING_DE) == 1
        time.sleep(supervisor.RESPAWN_S + 0.5)
        assert len(rig.stage.journal("robot", "starts")) == 3
        rig.stage.order(robot={})
        rig.up()


def test_the_capture_process_comes_back_and_is_told_of_the_running_tier(tmp_path):
    with Rig(tmp_path) as rig:
        rig.up()
        rig.stage.wait_for("capture", "bridge_start")
        rig.kill("capture")
        first, second = rig.stage.wait_for("capture", "bridge_start", 2)
        assert first["pid"] != second["pid"] and first["ingest_port"] == second["ingest_port"]
        assert rig.supervisor.phase == supervisor.UP and len(rig.stage.journal("robot", "starts")) == 1


def test_a_silent_capture_process_costs_its_question_and_is_replaced(tmp_path, monkeypatch):
    monkeypatch.setattr(supervisor, "CAPTURE_ANSWER_S", 0.5)
    with Rig(tmp_path, capture={"silent": True}) as rig:
        rig.stage.wait_for("capture", "starts")
        assert rig.supervisor.ask_capture("scan", "scan_result").result(10) is None
        rig.stage.order(capture={})
        rig.stage.wait_for("capture", "starts", 2)
        end = time.monotonic() + 10
        while (answer := rig.supervisor.ask_capture("scan", "scan_result").result(10)) is None:
            assert time.monotonic() < end
            time.sleep(0.05)
        assert answer["cameras"] == station_children.CAMERAS


def test_a_question_to_a_capture_process_that_dies_is_answered_at_once(tmp_path):
    with Rig(tmp_path, capture={"silent": True}) as rig:
        rig.stage.wait_for("capture", "starts")
        answer = rig.supervisor.ask_capture("scan", "scan_result")
        rig.stage.wait_for("capture", "scan")
        assert rig.supervisor.ask_capture("probe", "probe_result").result(10) == supervisor.BUSY, "one question at a time"
        rig.kill("capture")
        assert answer.result(10) is None


def test_the_newest_choice_is_the_last_one_told(tmp_path):
    """Each choice is read out of the kit beside the page's request: the slower one must not come last with the older kit."""
    class Slow(Place):
        has_read = threading.Event()

        def cameras(self):
            kit = self.kit
            if kit["profile"] == "legacy":
                self.has_read.set()
                time.sleep(1.0)
            return kit
    place = Slow()
    with Rig(tmp_path, place=place) as rig:
        rig.stage.wait_for("capture", "roles")
        place.has_read.clear()
        rig.supervisor.tell_the_cameras()
        assert place.has_read.wait(30)
        place.kit = {**place.kit, "profile": "tower_v1"}
        rig.supervisor.tell_the_cameras()
        told = rig.stage.wait_for("capture", "roles", 3)
        assert [entry["profile"] for entry in told] == ["legacy", "legacy", "tower_v1"]


def test_a_choice_in_the_moment_a_lesson_begins_is_the_next_capture_process_s_too(tmp_path):
    with Rig(tmp_path) as rig:
        rig.up()
        rig.stage.wait_for("capture", "bridge_start")
        chosen = [entry("cam-b", "scene", "", 12)]
        rig.place.kit = {**rig.place.kit, "roles": chosen}
        rig.supervisor.tell_the_cameras()
        assert rig.stage.wait_for("capture", "roles", 2)[-1]["roles"] == chosen
        rig.kill("capture")
        assert rig.stage.wait_for("capture", "bridge_start", 2)[-1]["roles"] == chosen


def test_what_was_found_out_about_a_camera_reaches_the_next_capture_process(tmp_path):
    """Also while somebody holds the kit's file. One of two of a model whose plug had bounced would be nobody's again."""
    class Held(Place):
        def cameras(self):
            raise OSError("somebody holds the file")
    found = {"role": "scene", "was": ["cam-a", 11], "path": "cam-a", "name": "Kamera", "arrived": 77, "sure": "twin"}
    with Rig(tmp_path, place=Held(), capture={"finds": found}) as rig:
        rig.up()
        assert rig.stage.wait_for("capture", "bridge_start")[-1]["roles"][0]["arrived"] == 11
        rig.supervisor.tell_capture("scan")
        capture_rig.wait_until(lambda: rig.place.known_cameras)
        rig.kill("capture")
        assert rig.stage.wait_for("capture", "bridge_start", 2)[-1]["roles"] == [entry("cam-a", "scene", "Kamera", 77, "twin")]


def test_a_child_that_reads_nothing_holds_nobody(tmp_path):
    """The one thread that owns every child writes into no pipe itself: a capture process that hangs in a driver and a line
    longer than what the pipe takes stood between a student and „Stoppen“."""
    class LongNames(Place):
        def prepare(self, use):
            return super().prepare(use)._replace(cameras={
                "roles": [entry("cam-a", "scene", "n" * 50_000)], "used": ["scene"], "profile": "legacy"})
    with Rig(tmp_path, place=LongNames(), capture={"hangs": True}) as rig:
        rig.up()
        asked = time.monotonic()
        assert rig.ask("stop", 20).outcome == supervisor.STOPPED and time.monotonic() - asked < 5
        assert [entry["event"]["event"] for entry in rig.stage.journal("robot", "told")] == ["shutdown"]


def test_a_child_whose_queue_is_full_is_hung_and_replaced(tmp_path):
    """No line is dropped for a child that lives on: it would work with half of what it was told."""
    with Rig(tmp_path, capture={"hangs": True}) as rig:
        first = rig.stage.wait_for("capture", "starts")[0]["pid"]
        rig.stage.order(capture={})
        for _ in range(200):
            rig.supervisor._events.put(lambda: rig.supervisor._tell_the_capture_process("bridge_stop", padding="x" * 1000))
        second = rig.stage.wait_for("capture", "starts", 2)[1]["pid"]
        assert second != first and not station_rig.is_alive(first)
        assert rig.supervisor.ask_capture("scan", "scan_result").result(10) is not None, "and the new one works"


@pytest.mark.parametrize("fault", ["what cannot be written", "a pipe that fails while the child lives"])
def test_an_order_that_cannot_be_given_ends_the_child(tmp_path, monkeypatch, fault):
    """Its writer was gone and the child lived on, mute: 64 orders later somebody noticed. Nobody lives on with half of what
    it was told, and the log says why."""
    with Rig(tmp_path) as rig:
        first = rig.stage.wait_for("capture", "starts")[0]["pid"]
        child = rig.supervisor._children[supervisor.CAPTURE]
        if fault == "what cannot be written":
            child.tell("bridge_stop", number=float("nan"))
        else:
            monkeypatch.setattr(child.control, "send", lambda event, **fields: os.write(-1, b""))
            child.tell("bridge_stop")
        second = rig.stage.wait_for("capture", "starts", 2)[1]["pid"]
        assert second != first and not station_rig.is_alive(first)
        assert rig.supervisor.ask_capture("scan", "scan_result").result(10) is not None
        rig.log()
        kind = "ValueError" if fault == "what cannot be written" else "OSError"
        assert f"could not be told 'bridge_stop' ({kind}" in rig.files()["station.log"]


def test_a_child_that_dies_while_it_is_told_something_is_no_fault_of_the_station(tmp_path, monkeypatch):
    """At a logoff Windows ends the children while the station still speaks to them. Its exit says that it is gone; „could not
    be told“ beside it sends whoever helps the class to the station."""
    with Rig(tmp_path) as rig:
        rig.stage.wait_for("capture", "starts")
        child = rig.supervisor._children[supervisor.CAPTURE]

        def died(event, **fields):
            child.process.kill()
            raise BrokenPipeError(32, "Broken pipe")
        monkeypatch.setattr(child.control, "send", died)
        child.tell("bridge_stop")
        rig.stage.wait_for("capture", "starts", 2)
        rig.log()
        text = rig.files()["station.log"]
        assert f"(process {child.process.pid}) ended with code" in text and "could not be told" not in text


def test_what_a_child_is_told_arrives_whole_and_in_order(tmp_path):
    with Rig(tmp_path) as rig:
        rig.stage.wait_for("capture", "starts")
        for number in range(supervisor.UNTOLD_MAX):
            rig.supervisor._events.put(
                lambda number=number: rig.supervisor._tell_the_capture_process("bridge_stop", number=number))
        entries = rig.stage.wait_for("capture", "bridge_stop", supervisor.UNTOLD_MAX)
        assert [entry["number"] for entry in entries] == list(range(supervisor.UNTOLD_MAX))
        assert len(rig.stage.journal("capture", "starts")) == 1


def test_what_a_tier_says_of_its_arm_is_added_to_the_last_look(tmp_path):
    """``arm_state`` is C4-09's to send, whole or in part (``Supervisor``'s docstring has the table). Whether the arm is
    under power is known while its tier lives; afterwards „Stoppen“ must not be judged by an old yes."""
    says = [{"event": "arm_state", "torqued": True, "follower_state": "holding"},
            {"event": "arm_state", "partial_samples": 3, "a word": "of a later version"}]
    with Rig(tmp_path, robot={"mute": True, "says": says}) as rig:
        rig.stage.wait_for("arm-link", "exits")
        rig.wait_for(supervisor.DOWN)
        looked = rig.supervisor.verdict
        assert looked.follower_port == "COM7" and looked.torqued is False
        rig.up()
        expected = looked._replace(torqued=True, follower_state="holding", partial_samples=3)
        end = time.monotonic() + 10
        while rig.supervisor.verdict != expected:
            assert time.monotonic() < end, rig.supervisor.verdict
            time.sleep(0.005)
        assert rig.ask("stop").outcome == supervisor.STOPPED
        assert rig.supervisor.verdict == expected._replace(torqued=None, partial_samples=0)


def says_limp(last: dict) -> dict:
    return {"says": [{"event": "arm_state", "torqued": True}, {"event": "arm_state", **last}]}


@pytest.mark.parametrize("last, kept", [({"torqued": False}, False), ({"torqued": None}, None), ({"torqued": True}, None)])
def test_a_limp_arm_is_still_limp_when_its_tier_is_gone(tmp_path, last, kept):
    """A tier says ``true`` before the torque comes on, so what it left limp nobody has switched on. The rest is unknown."""
    with Rig(tmp_path, robot=says_limp(last)) as rig:
        rig.up()
        end = time.monotonic() + 10
        while rig.supervisor.verdict.torqued is not last["torqued"]:
            assert time.monotonic() < end, rig.supervisor.verdict
            time.sleep(0.005)
        assert rig.ask("stop").outcome == supervisor.STOPPED and rig.supervisor.verdict.torqued is kept


@pytest.mark.parametrize("whose, limp", [("mine", False), ("another's", None)])
def test_a_limp_arm_of_before_another_account_s_turn_is_none_we_know(tmp_path, whose, limp):
    """The look is young enough for a start to go on without a new one, and in between the robot was somebody else's."""
    place = Place()
    with Rig(tmp_path, place=place) as rig:
        rig.stage.wait_for("arm-link", "exits")
        rig.wait_for(supervisor.DOWN)
        assert rig.supervisor.verdict.torqued is False and rig.supervisor.robot == "mine"
        place.whose = whose
        rig.up()
        assert rig.supervisor.robot == whose and rig.supervisor.verdict.torqued is limp


def test_the_first_pair_alone_is_told_that_a_student_asked_for_it(tmp_path, monkeypatch):
    """On the command line, where a forgotten word means: leave a limp arm limp."""
    monkeypatch.setattr(supervisor, "RESPAWN_S", 0.05)
    with Rig(tmp_path) as rig:
        rig.up()
        rig.kill("robot")
        rig.stage.wait_for("robot", "starts", 2)
        assert ["--asked-for" in entry["argv"] for entry in rig.stage.journal("robot", "starts")] == [True, False]
        given = ("--control", "4", "--arm-link", "5")
        assert supervisor.tier_argv(4, 5, True)[-5:] == [*given, "--asked-for"]
        assert supervisor.tier_argv(4, 5, False)[-4:] == list(given)


def test_a_second_question_to_the_cameras_is_told_they_are_busy(tmp_path):
    with Rig(tmp_path, capture={"silent": True}) as rig:
        rig.stage.wait_for("capture", "starts")
        rig.supervisor.ask_capture("scan", "scan_result")
        assert rig.supervisor.ask_capture("probe", "probe_result").result(10) == supervisor.BUSY


def test_a_program_windows_does_not_start_is_no_loose_cable(tmp_path, monkeypatch):
    """A protection program of the school blocks it: „USB-Kabel prüfen“ alone sent a class to the arm."""
    spawn = supervisor.spawn.spawn_child

    def blocked(argv, **how):
        if "robot" in argv:
            raise PermissionError(5, f"Zugriff verweigert: {how['stdin_lines']}")
        return spawn(argv, **how)
    monkeypatch.setattr(supervisor.spawn, "spawn_child", blocked)
    hops = station_rig.Hops(station_children.Stage(tmp_path / "stage"))
    with Rig(tmp_path, hops=hops) as rig:
        begun = time.monotonic()
        assert rig.ask("start").outcome == supervisor.CRASHED and time.monotonic() - begun < 20, "not READY_S long"
        said = rig.log()
        assert said.count("[FEHLER] " + texts_de.CHILD_BLOCKED_DE) == 1
        assert said.index("[FEHLER] " + texts_de.CHILD_BLOCKED_DE) < said.index("[FEHLER] " + texts_de.TIER_KEEPS_ENDING_DE)
        assert len(hops.secrets) == 3 and not [secret for secret in hops.secrets if secret in str(rig.files())]


def test_a_child_that_writes_much_on_its_stdout_is_not_held(tmp_path):
    """A full pipe stops the robot in a ``print``, its heartbeat with it."""
    with Rig(tmp_path, robot={"prints_out": 300}) as rig:
        rig.up()
        end = time.monotonic() + 10
        while "299: " not in rig.files().get("robot-tier.log", ""):
            assert time.monotonic() < end
            time.sleep(0.01)


def test_lines_that_are_no_events_end_no_listening(tmp_path):
    with Rig(tmp_path, robot={"babbles": True}) as rig:
        rig.up()
        rig.log()
        assert rig.files()["station.log"].count("a line that is no event") == 4


def test_a_fault_in_the_supervisor_costs_the_event_and_not_the_station(tmp_path, monkeypatch):
    """The one owner of the children, and an action that fails takes no other one along."""
    with Rig(tmp_path) as rig:
        rig.supervisor._events.put(lambda: {}["nobody"])
        rig.up()
        monkeypatch.setattr(rig.supervisor._hops, "close", lambda: 1 / 0)
        assert rig.ask("stop").outcome == supervisor.STOPPED
        rig.log()
        text = rig.files()["station.log"]
        assert "failed on an event (KeyError" in text and "could not tier gone (ZeroDivisionError" in text


def test_an_action_that_fails_takes_no_other_one_along(tmp_path, monkeypatch):
    """A tier that crashed: the cameras are told to stop although the page's end of it could not be closed."""
    with Rig(tmp_path) as rig:
        rig.up()
        rig.stage.wait_for("capture", "bridge_start")
        monkeypatch.setattr(rig.supervisor._hops, "close", lambda: 1 / 0)
        rig.kill("robot")
        rig.stage.wait_for("capture", "bridge_stop")


def test_no_pair_starts_beside_the_arm_link_of_a_look(tmp_path):
    """One process has the arm's port: the second one would find it taken."""
    with Rig(tmp_path, arm_link={"lingers_s": 0.7}) as rig:
        rig.up()
        rig.stage.wait_for("arm-link", "starts", 2)
        assert rig.stage.journal("arm-link", "exits")[0]["at"] < rig.stage.journal("arm-link", "starts")[1]["at"]


def test_a_tier_that_takes_no_pictures_is_sent_none(tmp_path):
    """The product's own tier has no ingest yet (C4-10): its ``ready`` names no port."""
    with Rig(tmp_path, robot={"ingest_port": None}) as rig:
        rig.up()
        assert rig.ask("stop").outcome == supervisor.STOPPED
        rig.log()
        assert not rig.stage.journal("capture", "bridge_start") and "takes no pictures" in rig.files()["station.log"]


def test_a_look_whose_arm_link_dies_found_no_arm(tmp_path):
    with Rig(tmp_path, arm_link={"look_hangs": True}) as rig:
        rig.stage.wait_for("arm-link", "asked")
        start = rig.supervisor.ask("start")
        rig.kill("arm-link")
        assert start.result(20) == supervisor.Answer(supervisor.NOT_READY, texts_de.LOOK_FAILED_DE)
        assert rig.supervisor.verdict.follower_code == "armlink_gone" and not rig.stage.journal("robot")


def test_a_child_that_is_gone_leaves_no_thread_behind(tmp_path):
    """Four of them serve each child: over a school day of crashes and restarts they would pile up."""
    with Rig(tmp_path) as rig:
        rig.up()
        rig.kill("robot")
        rig.wait_for(supervisor.WAITING)
        rig.wait_for(supervisor.UP)
        assert rig.ask("stop").outcome == supervisor.STOPPED
        end = time.monotonic() + 10
        while left := [thread.name for thread in threading.enumerate() if thread.name.startswith(("robot-tier-", "arm-link-"))]:
            assert time.monotonic() < end, left
            time.sleep(0.01)


def test_a_robot_that_cannot_be_asked_for_is_said_at_once(tmp_path, monkeypatch):
    """Whatever goes wrong before the arm link of a look is there: the look ends, and nobody waits a minute for it."""
    with Rig(tmp_path) as rig:
        rig.wait_for(supervisor.DOWN)
        monkeypatch.setattr(rig.place, "take", lambda use: 1 / 0)
        rig.supervisor.verdict = None
        assert rig.ask("start", 10) == supervisor.Answer(supervisor.NOT_READY, texts_de.LOOK_FAILED_DE)


def test_what_an_old_child_still_says_is_nobody_s(tmp_path):
    """Its lines can lie in the queue behind the start of the next one."""
    with Rig(tmp_path) as rig:
        rig.up()
        old = rig.supervisor._children[supervisor.ROBOT_TIER]
        rig.kill("robot")
        rig.wait_for(supervisor.WAITING)
        rig.wait_for(supervisor.UP)
        before, done = rig.supervisor.verdict, threading.Event()
        for event in ({"event": "arm_state", "torqued": True}, {"event": "ready", "internal_port": 1, "ingest_port": 2}):
            rig.supervisor._events.put(lambda event=event: rig.supervisor._told(supervisor.ROBOT_TIER, old, event["event"], event))
        rig.supervisor._watch(supervisor.ROBOT_TIER, old)                                  # its exit, once more
        rig.supervisor._events.put(done.set)
        assert done.wait(10) and rig.supervisor.verdict == before
        assert rig.supervisor.runs(supervisor.ROBOT_TIER) and rig.supervisor.phase == supervisor.UP
        assert not [entry for entry in rig.stage.journal("hops", "ready") if entry["event"]["internal_port"] == 1]


def test_a_preparation_nobody_waits_for_any_more_says_nothing(tmp_path):
    """„Stoppen“ in the middle of it, and then its refusal comes back."""
    with Rig(tmp_path) as rig:
        rig.place.takes_s, rig.place.refuses = 0.5, "Ein Grund von vorhin."
        start = rig.supervisor.ask("start")
        rig.wait_for(supervisor.PREPARING)
        assert rig.ask("stop").outcome == supervisor.STOPPED and start.result(5).outcome == supervisor.CANCELLED
        time.sleep(1.0)
        assert rig.supervisor.why_not != "Ein Grund von vorhin." and rig.supervisor.phase == supervisor.DOWN


def test_an_answer_nobody_waits_for_breaks_nothing():
    """A page that was closed: its request was cancelled."""
    gone, waiting = Future(), Future()
    gone.cancel()
    supervisor._give(gone, "x")
    supervisor._give(waiting, "y")
    assert waiting.result(1) == "y"


def test_the_school_s_proxy_is_asked_before_every_start_of_a_tier_and_not_waited_for_longer_than_agreed(tmp_path,
                                                                                                        monkeypatch):
    """P17: a laptop that went home loses the school's proxy with the next start; and a script that answers after a minute
    does not hold the lesson up. The environment is made after the answer, never while it changes."""
    monkeypatch.setattr(supervisor, "PROXY_S", 0.3)
    never, seen = threading.Event(), []
    with Rig(tmp_path) as rig:
        def look_up():
            seen.append(("asked", rig.place.prepared))
            return never
        monkeypatch.setattr(school_proxy.SCHOOL_PROXY, "look_up", look_up)
        started = time.monotonic()
        rig.up()
        assert 0.3 <= time.monotonic() - started < 10
        rig.kill("robot")
        rig.wait_for(supervisor.WAITING)
        rig.wait_for(supervisor.UP)
        assert seen == [("asked", 0), ("asked", 1)] and rig.place.prepared == 2


@pytest.mark.parametrize("session_end", [True, False])
def test_a_look_that_is_on_its_way_starts_nothing_after_the_end(tmp_path, monkeypatch, session_end):
    """The app ends while this account is still taking the robot: the arm link that would look for the arms comes to
    nobody. (Found by random attacks on the running supervisor.)"""
    taking, go_on = threading.Event(), threading.Event()

    class Slow(Place):
        def take(self, use):
            taking.set()
            go_on.wait(10)
            return super().take(use)
    with Rig(tmp_path, place=Slow()) as rig:
        assert taking.wait(10)
        rig.supervisor.leave(session_end)
        assert rig.supervisor._look_over.wait(10), "the look was told"
        go_on.set()
        rig.supervisor.done.result(10)
        time.sleep(0.5)
        assert len(rig.processes) == 1, "the capture process alone was ever started"


@pytest.mark.parametrize("how, why", [("refused", texts_de.FILE_FAILED_DE), ("raises", texts_de.START_FAILED_DE),
                                      ("too slow", texts_de.START_FAILED_DE)])
def test_a_restart_that_cannot_be_prepared_says_why(tmp_path, monkeypatch, how, why):
    """The student read „startet gleich neu“ and then nothing, beside an arm with nobody in charge."""
    with Rig(tmp_path) as rig:
        rig.up()
        if how == "refused":
            rig.place.refuses = why
        elif how == "raises":
            rig.place.prepare = lambda use: 1 / 0
        else:
            monkeypatch.setattr(supervisor, "PREPARE_S", 0.5)
            rig.place.takes_s = 2.0
        rig.kill("robot")
        rig.wait_for(supervisor.WAITING)
        rig.wait_for(supervisor.DOWN)
        assert rig.supervisor.last_end[0] == (supervisor.LOST, why)
        said = "[FEHLER] " + texts_de.NOT_BACK_DE.format(why=why)
        end = time.monotonic() + 5
        while said not in rig.log():
            assert time.monotonic() < end, rig.log()
            time.sleep(0.01)
        assert rig.log().count(said) == 1


def test_the_robot_is_held_while_something_runs_and_not_a_moment_longer(tmp_path, monkeypatch):
    """Each use has its own number: letting go of one never takes the robot from the next. A preparation nobody waited for
    any more lets go of what it took."""
    with Rig(tmp_path) as rig:
        def let_go(count):
            end = time.monotonic() + 10
            while len([1 for what, _ in rig.place.uses if what == "let go"]) < count:
                assert time.monotonic() < end, rig.place.uses
                time.sleep(0.005)
        rig.wait_for(supervisor.DOWN)
        let_go(1)
        rig.up()
        rig.kill("robot")
        rig.wait_for(supervisor.WAITING)
        rig.wait_for(supervisor.UP)
        assert ("let go", 2) not in rig.place.uses, "a restart is the same use"
        assert rig.ask("stop").outcome == supervisor.STOPPED
        let_go(2)
        assert rig.place.uses[0] == ("take", 1) and {number for _, number in rig.place.uses} == {1, 2}
        monkeypatch.setattr(supervisor, "PREPARE_S", 0.3)
        rig.place.takes_s = 1.0
        assert rig.ask("start").outcome == supervisor.NOT_PREPARED
        let_go(4)
        assert [entry for entry in rig.place.uses if entry[1] == 3].count(("let go", 3)) == 2, "once late as well"


def test_a_late_preparation_lets_go_of_its_own_use_and_never_of_the_lesson_s(tmp_path, monkeypatch):
    """The student clicked once more while the first preparation hung, and that start runs. When the first one comes back,
    letting go of the robot of NOW would leave a running lesson without its lock, and another account could start beside it."""
    monkeypatch.setattr(supervisor, "PREPARE_S", 0.3)
    with Rig(tmp_path) as rig:
        rig.wait_for(supervisor.DOWN)
        prepare, late, done = rig.place.prepare, threading.Event(), threading.Event()

        def first_hangs(use):
            monkeypatch.setattr(rig.place, "prepare", prepare)
            late.wait(20)
            done.set()
            return prepare(use)
        monkeypatch.setattr(rig.place, "prepare", first_hangs)
        assert rig.ask("start").outcome == supervisor.NOT_PREPARED
        hung = rig.supervisor._use
        monkeypatch.setattr(supervisor, "PREPARE_S", 60.0)
        rig.up()
        lesson, before = rig.supervisor._use, len(rig.place.uses)
        late.set()
        end = time.monotonic() + 10
        while ("let go", hung) not in rig.place.uses[before:]:
            assert time.monotonic() < end, rig.place.uses
            time.sleep(0.005)
        assert done.is_set() and lesson != hung and rig.supervisor.phase == supervisor.UP
        assert ("let go", lesson) not in rig.place.uses, "the lesson holds its robot"


def test_a_start_that_is_refused_is_in_the_log(tmp_path):
    """The page shows the reason once; whoever helps the class later reads the log."""
    with Rig(tmp_path) as rig:
        rig.wait_for(supervisor.DOWN)
        rig.place.refuses = "Der Ordner ist zu lang."
        assert rig.ask("start") == supervisor.Answer(supervisor.NOT_PREPARED, "Der Ordner ist zu lang.")
        rig.log()
        assert "the start is refused: Der Ordner ist zu lang." in rig.files()["station.log"]


def test_a_start_that_somebody_waits_for_is_answered_and_not_shouted(tmp_path, monkeypatch):
    monkeypatch.setattr(supervisor, "PREPARE_S", 0.5)
    with Rig(tmp_path) as rig:
        rig.wait_for(supervisor.DOWN)
        rig.supervisor.why_not = "Ein älterer Grund."
        rig.place.takes_s = 2.0
        assert rig.ask("start") == supervisor.Answer(supervisor.NOT_PREPARED, texts_de.START_FAILED_DE)
        assert not [line for line in rig.log() if "[FEHLER]" in line]


def test_a_start_that_is_refused_starts_nothing(tmp_path):
    with Rig(tmp_path) as rig:
        rig.place.refuses = "Der Kalibrier-Ordner ist blockiert."
        assert rig.ask("start") == (supervisor.NOT_PREPARED, "Der Kalibrier-Ordner ist blockiert.")
        rig.place.refuses, rig.place.in_use_by = None, "Der Roboter wird gerade benutzt."
        rig.supervisor.verdict = None
        assert rig.ask("start") == (supervisor.NOT_READY, "Der Roboter wird gerade benutzt.")
        assert not rig.stage.journal("robot")


def test_the_arms_are_looked_at_once_more_when_the_last_look_is_old(tmp_path, monkeypatch):
    with Rig(tmp_path) as rig:
        rig.stage.wait_for("arm-link", "exits")
        rig.wait_for(supervisor.DOWN)
        rig.up()
        assert len(rig.stage.journal("arm-link", "starts")) == 2, "the look at the start of the app was fresh"
        rig.ask("stop")
        monkeypatch.setattr(supervisor, "FRESH_S", 0.0)
        rig.stage.order(arm_link={"verdict": {"follower_code": "no_board", "follower_message": "Kein Arm da."}})
        assert rig.ask("start") == (supervisor.NOT_READY, "Kein Arm da.")
        assert len(rig.stage.journal("robot", "starts")) == 1


def test_every_look_says_which_arm_it_saw(tmp_path, monkeypatch):
    """The page speaks of the calibration of the arm at the cable, also before a start (D-20261224-notice-another-arm)."""
    first, second = "02000000000a", "02000000000b"
    with Rig(tmp_path, arm_link={"verdict": {**station_children.FOUND, "board": first}}) as rig:
        rig.stage.wait_for("arm-link", "exits")
        rig.wait_for(supervisor.DOWN)
        assert rig.place.boards == [first]
        monkeypatch.setattr(supervisor, "FRESH_S", 0.0)
        rig.stage.order(arm_link={"verdict": {**station_children.FOUND, "board": second}})
        rig.up()
        assert rig.place.boards == [first, second]


def test_two_clicks_from_two_pages_start_one_pair(tmp_path):
    with Rig(tmp_path, robot={"ready_after_s": 0.5}) as rig:
        rig.stage.wait_for("arm-link", "exits")
        answers = [rig.supervisor.ask("start") for _ in range(6)]
        outcomes = [answer.result(station_rig.WITHIN_S).outcome for answer in answers]
        assert outcomes.count(supervisor.STARTED) == 1 and set(outcomes) == {supervisor.STARTED, supervisor.BUSY}
        assert len(rig.stage.journal("robot", "starts")) == 1


def test_every_child_is_started_with_no_other_handle_of_the_station(tmp_path, monkeypatch):
    """Each gets its own ends and nothing else: an arm link that held the tier's control channel would keep a dead station
    alive for it."""
    given = []
    spawned = supervisor.spawn.spawn_child

    def noted(argv, *, inherit_handles=(), **how):
        given.append((argv[5], len(inherit_handles), how["env"].get("EDUBOTICS_CAMERA_BACKEND")))
        return spawned(argv, inherit_handles=inherit_handles, **how)
    monkeypatch.setattr(supervisor.spawn, "spawn_child", noted)
    with Rig(tmp_path) as rig:
        rig.up()
    assert given == [("capture", 2, "dshow"), ("arm-link", 1, None), ("arm-link", 1, None), ("robot", 2, None),
                     ("sandbox", 1, None)], (
        "and each with an environment the station made, the look's arm link too; the camera's is the capture process's alone")


def test_how_a_start_ended_is_noted_before_anybody_is_answered(tmp_path, monkeypatch):
    """A page asks ``/status`` as soon as it has its answer: it finds there what it was told, and how old it is."""
    reasons = []
    given = supervisor._give

    def answered(answer, value):
        if isinstance(value, supervisor.Answer) and value.outcome == supervisor.NOT_PREPARED:
            reasons.append((value, rig.supervisor.last_end))
        given(answer, value)
    monkeypatch.setattr(supervisor, "_give", answered)
    with Rig(tmp_path) as rig:
        assert rig.supervisor.last_end is None
        rig.place.refuses = texts_de.FILE_FAILED_DE
        rig.ask("start")
        ((answer, (noted, at)),) = reasons
        assert noted == answer == (supervisor.NOT_PREPARED, texts_de.FILE_FAILED_DE)
        assert time.monotonic() - WITHIN_S < at <= time.monotonic()
        assert rig.ask("stop").outcome == supervisor.NOTHING_RAN and rig.supervisor.last_end == (answer, at)
        rig.place.refuses = None
        rig.up()
        assert rig.supervisor.last_end is None
        rig.place.refuses = texts_de.KIT_FILE_BLOCKED_DE
        rig.kill("robot")
        rig.wait_for(supervisor.WAITING)
        rig.wait_for(supervisor.DOWN)
        assert rig.supervisor.last_end[0] == (supervisor.LOST, texts_de.KIT_FILE_BLOCKED_DE), "nobody clicked: it is there"


HELD, CUT = {"torqued": True}, {"held": False, "torqued": None, "follower_state": "absent", "follower_code": "no_board"}


def until(rig, why: str) -> None:
    """``arm_is_alone`` says ``why``; ``""``: nothing."""
    end = time.monotonic() + WITHIN_S
    while rig.supervisor.arm_is_alone != why:
        assert time.monotonic() < end, rig.supervisor.arm_is_alone
        time.sleep(0.01)


def test_an_arm_nobody_holds_is_warned_of_until_the_board_has_let_go(tmp_path):
    """From the end of its tier until the board has let go, or somebody knows better; no longer, since it is untrue then."""
    with Rig(tmp_path, robot={"arm": HELD}) as rig:
        station = rig.supervisor
        rig.stage.wait_for("arm-link", "exits")
        rig.wait_for(supervisor.DOWN)
        assert not station.arm_is_alone, "a limp arm"
        rig.up()
        until(rig, "")
        rig.ask("stop")
        assert station.arm_is_alone == arm_watch.ALONE
        lets_go_at = station.arm.until
        assert 0 <= time.monotonic() + arm_watch.LETS_GO_S - lets_go_at < 10
        station.arm.until = lets_go_at - arm_watch.LETS_GO_S                   # that much later
        assert not station.arm_is_alone
        station.arm.until = lets_go_at
        assert station.arm_is_alone
        assert rig.ask("look anew").outcome == supervisor.LOOKED and not station.arm_is_alone, "the board says it is limp"
        rig.stage.order(robot={"arm": HELD}, arm_link={"verdict": {**station_children.FOUND, "torqued": None}})
        rig.up()
        until(rig, "")
        rig.kill("robot")
        rig.wait_for(supervisor.WAITING)
        assert station.arm_is_alone, "a crash lets go of it as well"
        rig.wait_for(supervisor.UP)
        until(rig, "")
        rig.ask("stop")
        assert rig.ask("look anew").outcome == supervisor.LOOKED and station.arm_is_alone, "and a look that cannot say"


def looks(rig) -> int:
    return len(rig.stage.journal("arm-link", "starts"))


def test_the_station_looks_once_more_when_the_board_has_let_go(tmp_path, monkeypatch):
    """„Stoppen“ leaves an arm that is held; minutes later it is limp, and only a look knows it (C4-09)."""
    monkeypatch.setattr(arm_watch, "LETS_GO_S", 1.0)
    with Rig(tmp_path, robot={"arm": HELD}) as rig:
        rig.up()
        assert rig.ask("stop").outcome == supervisor.STOPPED
        before = looks(rig)
        assert rig.supervisor.verdict.torqued is None and rig.supervisor.arm_is_alone
        rig.stage.wait_for("arm-link", "exits", before + 1)
        rig.wait_for(supervisor.DOWN)
        assert rig.supervisor.verdict.torqued is False and not rig.supervisor.arm_is_alone
        time.sleep(1.5)
        assert looks(rig) == before + 1, "once, and it knows"


def test_a_board_that_was_started_anew_is_warned_of_again(tmp_path, monkeypatch):
    """Its key was pressed, and its 300 s began again: no clock of the station's can tell."""
    monkeypatch.setattr(arm_watch, "LETS_GO_S", 1.0)
    with Rig(tmp_path, arm_link={"verdict": {**station_children.FOUND, "torqued": True}}) as rig:
        rig.stage.wait_for("arm-link", "exits", 3)
        rig.stage.order(arm_link={"verdict": {**station_children.FOUND, "torqued": None}})
        rig.stage.wait_for("arm-link", "exits", 4)
        time.sleep(1.5)
        before = looks(rig)
        time.sleep(1.5)
        assert looks(rig) == before, "a look that cannot say is not repeated"


def test_no_look_comes_beside_an_environment(tmp_path, monkeypatch):
    monkeypatch.setattr(arm_watch, "LETS_GO_S", 1.0)
    monkeypatch.setattr(arm_watch, "BLIP_S", 0.1)
    with Rig(tmp_path, robot={"arm": HELD}) as rig:
        rig.up()
        rig.stage.order(robot={"arm": CUT})
        until(rig, arm_watch.CUT_OFF)
        before = looks(rig)
        until(rig, "")
        time.sleep(1.5)
        assert rig.supervisor.phase == supervisor.UP and looks(rig) == before


def test_a_cable_that_is_pulled_in_a_lesson_is_told_and_one_that_is_back_is_not(tmp_path, monkeypatch):
    """Its tier lives on and looks for the board; nobody but the tier can say that no heartbeat goes out (R1-M1)."""
    monkeypatch.setattr(arm_watch, "BLIP_S", 0.3)
    with Rig(tmp_path, robot={"arm": HELD}) as rig:
        rig.up()
        until(rig, "")
        rig.stage.order(robot={"arm": CUT})
        until(rig, arm_watch.CUT_OFF)
        assert rig.supervisor.phase == supervisor.UP and rig.supervisor.verdict.follower_code == "no_board"
        rig.stage.order(robot={"arm": HELD})
        until(rig, "")


def test_a_tier_that_falls_silent_is_told_while_its_process_lives(tmp_path, monkeypatch):
    """It says ``ready`` and nothing more, as one that hangs, or one that was built before this contract."""
    monkeypatch.setattr(arm_watch, "SILENT_S", 1.0)
    with Rig(tmp_path, robot={"mute": True}, arm_link={"verdict": {**station_children.FOUND, "torqued": None}}) as rig:
        rig.up()
        until(rig, arm_watch.SILENT)
        assert rig.supervisor.phase == supervisor.UP


def test_nobody_but_the_tier_speaks_for_the_arm():
    station = supervisor.Supervisor(None, None, None)
    station.arm.was_left(100.0)
    station.arm.tier_starts(1)
    child, word = types.SimpleNamespace(number=1), {"event": "arm_state", "held": True, "torqued": True}
    for name in (supervisor.CAPTURE, supervisor.SANDBOX):
        station._heard(name, child, "arm_state", word)
        assert station.arm_is_alone
    station._heard(supervisor.ROBOT_TIER, child, "arm_state", word)
    assert not station.arm_is_alone


def test_a_tier_that_windows_did_not_start_let_go_of_nothing(tmp_path, monkeypatch):
    """Its look could not say how the arm is; a program that never ran is no reason to warn of it."""
    monkeypatch.setattr(supervisor, "RESPAWN_S", 0.05)
    spawn = supervisor.spawn.spawn_child

    def blocked(argv, **how):
        if "robot" in argv:
            raise OSError("a scanner")
        return spawn(argv, **how)
    monkeypatch.setattr(supervisor.spawn, "spawn_child", blocked)
    with Rig(tmp_path, arm_link={"verdict": {**station_children.FOUND, "torqued": None}}) as rig:
        assert rig.ask("start").outcome == supervisor.CRASHED
        assert not rig.supervisor.arm_is_alone and not rig.stage.journal("robot")


def test_a_station_that_is_busy_does_not_take_its_tier_for_silent(tmp_path, monkeypatch):
    """Windows and a scanner may hold the start of a process for longer than the tier may be silent."""
    monkeypatch.setattr(arm_watch, "SILENT_S", 1.5)
    with Rig(tmp_path, robot={"arm": HELD, "word_s": 0.2}) as rig:
        rig.up()
        until(rig, "")
        busy, free = threading.Event(), threading.Event()
        rig.supervisor._events.put(lambda: (busy.set(), free.wait(WITHIN_S)))
        assert busy.wait(WITHIN_S)
        end = time.monotonic() + 3 * arm_watch.SILENT_S
        try:
            while time.monotonic() < end:
                assert not rig.supervisor.arm_is_alone
                time.sleep(0.01)
        finally:
            free.set()


def test_a_look_that_cannot_be_ended_puts_no_hand_at_risk(tmp_path, monkeypatch):
    """Its arm link never puts an arm under power: „schalte sein Netzteil aus“ is for a part of the environment."""
    kill = supervisor._Child.kill
    with Rig(tmp_path) as rig:
        rig.stage.wait_for("arm-link", "exits")
        rig.wait_for(supervisor.DOWN)
        rig.stage.order(arm_link={"look_hangs": True})
        monkeypatch.setattr(supervisor, "LOOK_S", 0.3)
        monkeypatch.setattr(supervisor, "KILL_WAIT_S", 0.3)
        monkeypatch.setattr(supervisor._Child, "kill", lambda child: None)
        assert rig.ask("look anew").outcome == supervisor.LOOK_HUNG
        assert rig.supervisor.phase == supervisor.LOOKING and not rig.supervisor.stuck
        monkeypatch.setattr(supervisor._Child, "kill", kill)
        rig.wait_for(supervisor.DOWN)


def test_the_time_of_the_arm_counts_from_the_last_of_the_pair(tmp_path, monkeypatch):
    """The tier's last word was that it is held: then an arm link that hangs may have held it until it is gone."""
    kill = supervisor._Child.kill
    with Rig(tmp_path, robot={"arm": {**HELD, "held": True}}) as rig:
        rig.stage.wait_for("arm-link", "exits")
        rig.wait_for(supervisor.DOWN)
        monkeypatch.setattr(supervisor, "ARM_LINK_END_S", 0.3)
        monkeypatch.setattr(supervisor, "KILL_WAIT_S", 0.3)
        rig.stage.order(arm_link={"ignores_the_end": True})
        monkeypatch.setattr(supervisor._Child, "kill", lambda child: None)
        rig.up()
        assert rig.ask("stop").outcome == supervisor.STUCK and rig.supervisor.stuck
        rig.supervisor.arm.until -= arm_watch.LETS_GO_S                # it hangs for five minutes
        assert not rig.supervisor.arm_is_alone
        monkeypatch.setattr(supervisor._Child, "kill", kill)
        rig.wait_for(supervisor.DOWN)
        assert rig.supervisor.arm_is_alone and not rig.supervisor.stuck


@pytest.mark.parametrize("first", ["robot", "arm-link"])
def test_the_arm_s_minutes_begin_once_whichever_of_the_pair_goes_first(tmp_path, monkeypatch, first):
    """What the next one is told is what is left of them, not that they begin when the robot is let go of."""
    monkeypatch.setattr(supervisor, "RESPAWN_S", 60.0)
    with Rig(tmp_path, robot={"arm": {**HELD, "held": True}}) as rig:
        rig.up()
        rig.kill(first)
        rig.wait_for(supervisor.WAITING)
        assert rig.supervisor.arm.left_s() > arm_watch.LETS_GO_S - 30
        rig.supervisor.arm.until -= 200
        assert rig.supervisor.arm.left_s() < arm_watch.LETS_GO_S - 199


@pytest.mark.parametrize("arm, warned", [({"torqued": False}, False), ({"torqued": None}, False), (HELD, True)],
                         ids=["laid down", "never under power", "under power"])
def test_an_end_warns_of_an_arm_that_somebody_put_under_power(tmp_path, arm, warned):
    """A look found it limp, and a tier says so BEFORE it gives it power: whoever never said it, never did."""
    with Rig(tmp_path, robot={"arm": arm}) as rig:
        rig.stage.wait_for("arm-link", "exits")
        rig.wait_for(supervisor.DOWN)
        assert rig.supervisor.verdict.torqued is False
        rig.up()
        until(rig, "")
        rig.ask("stop")
        assert bool(rig.supervisor.arm_is_alone) is warned


@pytest.mark.parametrize("slow", [False, True], ids=["as it is", "read late"])
def test_the_last_word_of_a_tier_counts_after_its_end(tmp_path, monkeypatch, slow):
    """It laid the arm down and ended (C5-04): two threads see that, and the end may come first."""
    heard = supervisor.Supervisor._heard

    def late(self, name, child, said, event):
        if event.get("torqued") is False:
            child.process.wait(WITHIN_S)
            time.sleep(0.2)
        heard(self, name, child, said, event)
    if slow:
        monkeypatch.setattr(supervisor.Supervisor, "_heard", late)
    with Rig(tmp_path, robot={"arm": HELD, "lays_down": True}) as rig:
        rig.up()
        assert rig.ask("stop").outcome == supervisor.STOPPED
        assert not rig.supervisor.arm_is_alone and rig.supervisor.verdict.torqued is False


def test_tiers_that_die_before_they_are_ready_warn_of_no_limp_arm(tmp_path, monkeypatch):
    """Three of them in a row, after a look that found it limp (R1 NIT 1)."""
    monkeypatch.setattr(supervisor, "RESPAWN_S", 0.05)
    with Rig(tmp_path, robot={"ready": False, "exit_code": 1}) as rig:
        assert rig.ask("start").outcome == supervisor.CRASHED
        assert not rig.supervisor.arm_is_alone and rig.supervisor.verdict.torqued is False, "no reading is no news"


def test_a_station_that_starts_beside_an_arm_under_power_warns_of_it(tmp_path):
    """The one before it is gone with everything it knew; the board is asked at the start of the app."""
    with Rig(tmp_path, arm_link={"verdict": {**station_children.FOUND, "torqued": True}}) as rig:
        rig.stage.wait_for("arm-link", "exits")
        rig.wait_for(supervisor.DOWN)
        assert rig.supervisor.last_end is None and rig.supervisor.arm_is_alone
        lets_go_at = rig.supervisor.arm.until
        assert rig.ask("look anew").outcome == supervisor.LOOKED
        assert rig.supervisor.arm.until == lets_go_at, "a look is no heartbeat: the board lets go when it would have"


@pytest.mark.skipif(os.name != "posix", reason="SIGSTOP; on Windows test_supervisor's walk covers a child that hangs")
@pytest.mark.parametrize("who", ["robot", "arm-link"])
def test_a_frozen_child_is_killed_when_its_time_is_over(tmp_path, monkeypatch, who):
    monkeypatch.setattr(supervisor, "ROBOT_TIER_STOP_BUDGET_S", 1.0)
    monkeypatch.setattr(supervisor, "ARM_LINK_END_S", 1.0)
    with Rig(tmp_path) as rig:
        rig.up()
        rig.freeze(who)
        assert rig.ask("stop").outcome == supervisor.STOPPED
        assert rig.alive() == 1


def test_a_camera_s_own_bytes_go_through_every_real_process(tmp_path, product_python, monkeypatch, record_property):  # noqa: F811
    """Camera, capture process, the proof on the wire, the real tier's ingest, its bus, its picture server: what the page's
    camera tile and the recorder get is what the camera sent, for the camera of that role."""
    import http.client

    monkeypatch.setattr(policy, "long_paths", lambda: True)             # a test's own folder has a long name
    root, account = tmp_path / "root", policy.Account(ports.user_sid(), ports.account_name())
    kit = kit_state.KitState(tmp_path / "kit", False, account)
    cameras = {"scene": fake_pc.Camera("tower"), "gripper": fake_pc.Camera("wrist", fake_pc.WRIST_KIND)}
    pc = fake_pc.PC(*cameras.values())
    kit.take("test")
    kit.change(wrist_camera=True, camera_roles=[
        kit_state.camera_of(chosen["path"], chosen["name"], chosen["arrived"], chosen["sure"]) | {"role": chosen["role"]}
        for chosen in fake_pc.entries(roles.Roles(), pc, **cameras)])
    kit.release("test")
    adapter = capture_rig.Adapter(capture_rig.Stage(tmp_path / "pc", [
        {"name": "tower", "fps": 30.0}, {"name": "wrist", "kind": fake_pc.WRIST_KIND, "fps": 30.0}]))

    def tier(*given):
        return [str(product_python), *supervisor.tier_argv(*given)[1:]]
    with Rig(tmp_path, place=robot_env.Place(root, root / "settings.json", kit), tier=tier, capture_process=adapter) as rig:
        rig.stage.wait_for("arm-link", "exits")
        begun = time.monotonic()
        assert rig.ask("start", within_s=supervisor.READY_S).outcome == supervisor.STARTED, rig.files()
        port = rig.stage.wait_for("hops", "ready")[-1]["event"]["internal_port"]
        for role, camera in cameras.items():
            page = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
            page.request("GET", f"/video/stream?type=ros_compressed&topic=/{role}/image_raw", headers={
                internal_zone.HEADER: rig.supervisor._hops.secrets[-1]})
            answer = page.getresponse()
            assert answer.status == 200
            wanted = fake_pc.picture(camera.name)
            got = reads.until(lambda: answer.read1(65536), lambda got: wanted in got or len(got) >= 4 * len(wanted))
            assert wanted in got, role
            page.close()
        record_property("first_picture_after_the_click_s", round(time.monotonic() - begun, 2))
        assert rig.ask("stop").outcome == supervisor.STOPPED
        assert not [line for line in rig.log() if line.startswith("[FEHLER]")]


def test_the_real_tier_starts_and_stops(tmp_path, product_python, record_property, monkeypatch):  # noqa: F811
    """Today's node on the runtime with its Daten sidecar, started by the product's supervisor in the environment the
    station makes on this very PC: the measured start is what ``READY_S`` is held to."""
    monkeypatch.setattr(policy, "long_paths", lambda: True)             # a test's own folder has a long name
    root = tmp_path / "root"
    place = robot_env.Place(root, root / "settings.json", kit_state.KitState(
        tmp_path / "kit", False, policy.Account(ports.user_sid(), ports.account_name())))

    def tier(*given):
        return [str(product_python), *supervisor.tier_argv(*given)[1:]]
    with Rig(tmp_path, place=place, tier=tier, capture={}) as rig:
        rig.stage.wait_for("arm-link", "exits")
        started = time.monotonic()
        answer = rig.ask("start", within_s=supervisor.READY_S)
        ready_s = time.monotonic() - started
        assert answer.outcome == supervisor.STARTED, (answer, rig.files())
        assert 2 * ready_s < supervisor.READY_S
        record_property("ready_s", round(ready_s, 2))
        ready = rig.stage.wait_for("hops", "ready")[-1]["event"]
        assert isinstance(ready["internal_port"], int) and rig.stage.wait_for("hops", "port")[0]["event"]["name"] == "daten"
        assert (root / "run" / "robot-key" / robot_env.KEY_FILE).is_file() and (root / "datasets").is_dir()
        (bridge,) = rig.stage.wait_for("capture", "bridge_start")
        assert 0 < bridge["ingest_port"] < 65536 and bridge["ingest_port"] != ready["internal_port"]
        with socket.create_connection(("127.0.0.1", bridge["ingest_port"]), timeout=10) as camera:
            ingest_handshake.greet(camera, bridge["preamble"])       # the tier has the preamble the capture process got
        stopping = time.monotonic()
        assert rig.ask("stop").outcome == supervisor.STOPPED
        record_property("stop_s", round(time.monotonic() - stopping, 2))
        log = (tmp_path / "logs" / "robot-tier.log").read_text("utf-8")
        assert "refusing to start" not in log and "Traceback" not in log, log[-3000:]
        assert [line for line in rig.log() if line == texts_de.PHASES_DE["starting", "up"]]
