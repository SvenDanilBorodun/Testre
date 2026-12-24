# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""One contract for the children other packages bring (spec C, C4-08a; seam §1; Appendix 4 B1.2, B1.3).

What ``supervisor.Supervisor`` needs of an arm link, of a capture process and of what a robot tier says of its arm, each
demand its own test, run against every implementation in ``ARM_LINKS``, ``CAPTURES`` and ``TIERS``. Those are the stand-ins
and the product's: its adapter with spec B's own process, without a board and with a soft one, and its tier beside each of
the two. C4-10 adds its capture process to the list and changes nothing else here: what passes both is what the supervisor
was built on.
"""

from __future__ import annotations

import contextlib
import json
import multiprocessing
import os
from pathlib import Path
import subprocess
import sys
import threading
import time

import pytest

NATIVE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import family  # noqa: E402
import product_path  # noqa: E402
import arm_words  # noqa: E402
import capture_rig  # noqa: E402
import station_children  # noqa: E402
from test_robot_tier_boot import product_python  # noqa: E402,F401
from edubotics_proc import channel, spawn  # noqa: E402  (station_children put native/engine on the path)
from edubotics_station import arm_watch, armlink_adapter, capture_adapter, robot_env, supervisor  # noqa: E402
from test_robot_tier_boot import tier_environment  # noqa: E402

pytestmark = pytest.mark.stack
START_S = 30.0           # a Python that imports the arm link says its first word 0.2 s after its start on a workstation

# The arm link's own main, on a PC with no board: ``discover`` is its parameter for that, and no port is ever opened.
WITHOUT_A_BOARD = product_path.CODE + """
from edubotics_armlink.__main__ import main
sys.exit(main(sys.argv[1:], discover=lambda core: (None, None, "no_board")))
"""


class WithoutABoard(armlink_adapter.ArmLink):
    """The product's adapter and spec B's process on a PC that has no arm."""

    def __init__(self, folder: Path) -> None:
        self._code = WITHOUT_A_BOARD

    def argv(self, ipc_handle: int) -> list[str]:
        return spawn.python_argv("-c", self._code, "--ipc-handle", str(ipc_handle))


class WithABoard(WithoutABoard):
    """… and with spec B's soft board, C code on a simulated arm (``edubotics_devboard.armlink_child``)."""

    def argv(self, ipc_handle: int) -> list[str]:
        code = product_path.CODE + f"sys.path.append({str(NATIVE / 'devboard')!r})\n" + (
            "import runpy; sys.argv[0] = 'armlink_child'\n"
            "runpy.run_module('edubotics_devboard.armlink_child', run_name='__main__')")
        return spawn.python_argv("-c", code, "--ipc-handle", str(ipc_handle))


def each_of(kinds: dict) -> list:
    return [pytest.param(name, marks=pytest.mark.skipif(sys.platform == "win32" and name.endswith("with a soft board"),
                                                        reason="spec B's soft board needs a C compiler")) for name in kinds]


ARM_LINKS = {"the stand-in": station_children.ArmLink, "spec B's, without a board": WithoutABoard,
             "spec B's, with a soft board": WithABoard}
CAPTURES = {"the stand-in": station_children.Capture, "the product": lambda folder: capture_adapter.Capture(),
            "the product, with cameras": lambda folder: capture_rig.Adapter(capture_rig.Stage(folder, [{"name": "tower"}]))}


class StandInTier:
    arm_link = environment = powers = None

    def __init__(self, folder: Path) -> None:
        station_children.Stage(folder).order(robot={"finalizes_s": 1.5, "word_s": 0.5 * arm_watch.WORD_S})
        self.argv = station_children.tier_argv(folder)


class TierWithoutABoard:
    """The product's tier with its own arguments, and an end that takes longer than it may be silent, as after a long
    recording. The path comes from here: GitHub's Linux machines have no path file of ours."""

    kind, powers = WithoutABoard, False
    CODE = product_path.CODE + f"""
import time
from edubotics_runtime.node import Node
destroy = Node.destroy_node
Node.destroy_node = lambda node: (time.sleep({1.2 * arm_watch.WORD_S}), destroy(node))[1]
from edubotics_robot.__main__ import main
sys.exit(main())
"""

    def __init__(self, folder: Path) -> None:
        folder.mkdir()
        self.arm_link, self.environment = self.kind(folder), tier_environment(folder)

    def argv(self, control: int, arm_link: int, asked_for: bool) -> list[str]:
        own = supervisor.tier_argv(control, arm_link, asked_for)
        return spawn.python_argv("-c", self.CODE, *own[own.index("edubotics_robot") + 1:])


class TierWithABoard(TierWithoutABoard):
    kind, powers = WithABoard, True


TIERS = {"the stand-in": StandInTier, "the product's, without a board": TierWithoutABoard,
         "the product's, with a soft board": TierWithABoard}


class Started:
    """A child as the supervisor starts it, ended on every way out."""

    def __init__(self, argv: list, handles: list, lines=(), environment=None) -> None:
        self.process = spawn.spawn_child(argv, inherit_handles=handles, stdin_lines=lines,
                                         env=environment or robot_env.handed_on(os.environ))
        self.said: list = []
        self.streams = [threading.Thread(target=lambda stream=stream: self.said.extend(stream), daemon=True)
                        for stream in (self.process.stdout, self.process.stderr)]
        for stream in self.streams:
            stream.start()

    def __enter__(self) -> "Started":
        return self

    def __exit__(self, *exc) -> None:
        if self.process.poll() is None:
            family.end(self.process.pid)
        self.process.wait(START_S)


@pytest.fixture(params=each_of(ARM_LINKS))
def arm_link(request, tmp_path):
    return ARM_LINKS[request.param](tmp_path)


def started_arm_link(adapter) -> tuple:
    ours, theirs = multiprocessing.Pipe(duplex=True)
    started = Started(adapter.argv(theirs.fileno()), [theirs.fileno()])
    theirs.close()
    return started, ours


def test_an_arm_link_is_one_command_for_one_end_of_a_pipe(arm_link):
    argv = arm_link.argv(4711)
    assert argv[:4] == spawn.python_argv() and all(isinstance(part, str) for part in argv) and "4711" in argv


def test_an_arm_link_looks_once_and_ends_with_its_client(arm_link, record_property):
    """The supervisor closes its end after ``look``; no signal, no second session."""
    started, ours = started_arm_link(arm_link)
    with started:
        begun = time.monotonic()
        verdict = arm_link.look(ours)
        record_property("looked_s", round(time.monotonic() - begun, 3))
        assert isinstance(verdict, supervisor.Verdict)
        assert verdict.follower_code == "ok" or verdict.follower_message, "a refusal has its German sentence"
        ours.close()
        assert started.process.wait(supervisor.ARM_LINK_END_S) == 0, started.said


def test_an_arm_link_waits_for_a_client_that_is_slow_and_ends_with_one_that_never_spoke(arm_link):
    """The tier's Python starts after it and loads for seconds; and a pair whose tier could not be started leaves an arm
    link that nobody ever spoke to: 4, spec B's code for it, or 3 when its Python had not come as far as the pipe before the
    other end was gone (a loaded PC). The supervisor goes by neither."""
    started, ours = started_arm_link(arm_link)
    with started:
        time.sleep(2.0)
        assert started.process.poll() is None, started.said
        ours.close()
        assert started.process.wait(supervisor.ARM_LINK_END_S) in (3, 4)


def test_an_arm_link_whose_client_died_before_it_had_loaded_ends_by_itself(arm_link):
    """A tier that dies in the first moments of a start: nobody opened a port yet, so the pair is gone at once and comes back
    as after any other crash. 3, spec B's code for an end that is none, or 4 when it was just fast enough."""
    started, ours = started_arm_link(arm_link)
    ours.close()
    with started:
        assert started.process.wait(START_S) in (3, 4)
        for stream in started.streams:
            stream.join(START_S)
        assert not [line for line in started.said if b"Traceback" in line], started.said


def test_a_look_at_an_arm_link_that_dies_raises(arm_link):
    """The supervisor kills one that takes too long; the thread that looks has to come back from it."""
    started, ours = started_arm_link(arm_link)
    with started:
        time.sleep(0.5)
        started.process.kill()
        started.process.wait(START_S)
        begun = time.monotonic()
        with pytest.raises(Exception):
            arm_link.look(ours)
        assert time.monotonic() - begun < supervisor.KILL_WAIT_S


def test_the_station_brings_the_product_s_arm_link_and_capture_process():
    children = supervisor.children()
    assert {name: type(child) for name, child in children.items()} == {"arm_link": armlink_adapter.ArmLink,
                                                                       "capture": capture_adapter.Capture}
    assert children["arm_link"].argv(7) == spawn.python_argv("-m", "edubotics_armlink", "--ipc-handle", "7")


@pytest.fixture(params=CAPTURES)
def capture(request, tmp_path, product_python, monkeypatch):  # noqa: F811
    """The product's runs on the interpreter staged for it, or where there is none on one whose path the product wrote."""
    if capture_adapter.interpreter() == sys.executable:
        monkeypatch.setattr(capture_adapter, "interpreter", lambda: str(product_python))
    return CAPTURES[request.param](tmp_path)


def started_capture(adapter) -> tuple:
    control, theirs = channel.pair()
    pictures, sink = multiprocessing.Pipe(duplex=False)
    sink = channel.ChildEnd(sink)
    started = Started(adapter.argv(theirs.number, sink.number), [theirs.number, sink.number])
    theirs.close()
    sink.close()
    pictures.close()                             # the station that starts it has gone, for all its previews know
    return started, control


def answered(control, wanted: str) -> dict:
    end = time.monotonic() + supervisor.CAPTURE_ANSWER_S
    while time.monotonic() < end:
        event = control.receive(1.0)
        if event is not None and event["event"] == wanted:
            return event
    raise AssertionError(f"no {wanted}")


def test_a_capture_process_says_how_it_is_and_answers_scan_and_probe(capture):
    started, control = started_capture(capture)
    with started:
        state = answered(control, "state")
        assert isinstance(state["ok"], bool) and all(isinstance(state[name], str) for name in ("code", "message"))
        assert state["ok"] or state["message"], "whoever opens no camera says why"
        control.send("scan")
        cameras = answered(control, "scan_result")["cameras"]
        assert all(isinstance(camera["path"], str) and isinstance(camera["name"], str) for camera in cameras)
        control.send("probe", device="cam-a", arrived=1)
        result = answered(control, "probe_result")
        assert {type(result["reason_de"]), type(result["log_de"])} <= {str, type(None)}


def test_a_capture_process_takes_a_second_bridge_and_ends_when_told(capture, tmp_path):
    """The tier was respawned: the port and the preamble are new, and the first bridge was told to stop."""
    started, control = started_capture(capture)
    with started:
        for port in (41001, 41002):
            control.send("bridge_start", ingest_port=port, preamble="p" * 43, roles=[], used=[], profile="legacy")
            control.send("bridge_stop")
        control.send("scan")
        answered(control, "scan_result")
        control.send("shutdown")
        assert started.process.wait(supervisor.CAPTURE_END_S) == 0, started.said


def test_a_capture_process_ends_with_the_station(capture):
    started, control = started_capture(capture)
    with started:
        answered(control, "state")
        control.close()
        assert started.process.wait(supervisor.CAPTURE_END_S) == 0, started.said


WRITER = """
import sys
sys.path[:0] = sys.argv[1:3]
import station_children
stage = station_children.Stage(sys.argv[3])
for number in range(300):
    stage.note("robot", "note", number=number, padding="x" * 200)
"""


@pytest.fixture
def nobody_is_left(tmp_path):
    yield
    family.nobody_is_left(tmp_path)


@pytest.mark.usefixtures("nobody_is_left")
@pytest.mark.parametrize("name", each_of(TIERS))
def test_a_robot_tier_speaks_of_its_arm_until_it_is_gone(name, tmp_path):
    """The contract in ``arm_watch.py``, on the wire: at least every ``WORD_S``, before ``ready`` and after ``shutdown``."""
    tier = TIERS[name](tmp_path / "stage")
    control, theirs = channel.pair()
    link, its = multiprocessing.Pipe(duplex=True)
    rows, ready = [], threading.Event()
    beside = contextlib.nullcontext() if tier.arm_link is None else Started(tier.arm_link.argv(link.fileno()), [link.fileno()])
    with beside, Started(tier.argv(theirs.number, its.fileno(), True), [theirs.number, its.fileno()], ("s" * 43, "p" * 43),
                         tier.environment) as started:
        theirs.close()
        its.close()
        if tier.arm_link is not None:
            link.close()                         # as the station does: whoever keeps an end never sees the other die

        def read() -> None:
            for line in control.lines():
                event = json.loads(line)
                if event["event"] == "arm_state":
                    rows.append((time.monotonic(), event))
                elif event["event"] == "ready":
                    ready.set()
        reader = threading.Thread(target=read, daemon=True)
        reader.start()
        assert ready.wait(supervisor.READY_S), started.said[-20:]
        assert rows, "whoever sees it ready knows already how the arm is"
        time.sleep(arm_watch.WORD_S * 1.8)
        told = time.monotonic()
        control.send("shutdown")
        started.process.wait(supervisor.ROBOT_TIER_STOP_BUDGET_S)
        over = time.monotonic()
        reader.join(START_S)
    link.close()
    assert len(rows) > 2 and arm_words.breaches(rows, over) == []
    assert rows[-1][1]["held"] is False and rows[-1][0] > told, "it lets go of the arm before it is gone, and says so"
    if tier.powers is not None:
        assert over - told > arm_watch.WORD_S, "its end was to be a long one"
        assert any(row["held"] and row["torqued"] for _, row in rows) is tier.powers


STARTS_ANOTHER = """
import subprocess, sys, time
subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
print("there", flush=True)
time.sleep(60)
"""


@pytest.mark.skipif(sys.platform == "win32", reason="there the job of a child ends what it had started")
def test_what_a_killed_process_had_started_is_ended_and_seen_if_not(tmp_path, monkeypatch):
    monkeypatch.setattr(family, "WITHIN_S", 1.0)

    def started() -> subprocess.Popen:
        process = subprocess.Popen([sys.executable, "-c", STARTS_ANOTHER], stdout=subprocess.PIPE,
                                   env={**os.environ, "MARK": str(tmp_path / "stage")})
        assert process.stdout.readline() == b"there\n"
        return process
    process = started()
    left = family.started_by(process.pid)
    process.kill()
    process.wait(START_S)
    with pytest.raises(AssertionError, match="time.sleep"):
        family.nobody_is_left(tmp_path)
    family.end_these(left)
    process = started()
    family.end(process.pid)
    process.wait(START_S)
    family.nobody_is_left(tmp_path)


def test_every_breach_of_that_contract_is_seen():
    word = {"held": True, "torqued": True, "follower_state": "ok"}
    limp, alone = {**word, "torqued": False}, {**word, "held": False}
    assert arm_words.breaches([(0, limp), (4, word), (8, {**alone, "torqued": None, "follower_state": "absent"}), (12, alone)], 13) == []
    for rows, over in (([], None), ([(0, {"held": True, "torqued": True})], None), ([(0, {**word, "held": 1})], None),
                       ([(0, {**word, "torqued": "yes"})], None), ([(0, {**word, "follower_state": "absent"})], None),
                       ([(0, limp), (1, alone)], None), ([(0, word), (6, word)], None), ([(0, word)], 6)):
        assert len(arm_words.breaches(rows, over)) == 1, rows


def test_the_stage_loses_no_line_of_many_children_at_once(tmp_path):
    """Windows appends in two steps, to the end and then the write: children that share one file write over each other
    there (the first run on GitHub's machine read lines that began in the middle)."""
    argv = spawn.python_argv("-c", WRITER, str(Path(spawn.__file__).resolve().parents[1]),
                             str(Path(station_children.__file__).parent), str(tmp_path))
    writers = [subprocess.Popen(argv) for _ in range(6)]
    try:
        assert [writer.wait(60) for writer in writers] == [0] * 6
    finally:
        for writer in writers:
            writer.kill()
    entries = station_children.Stage(tmp_path).journal("robot", "note")
    assert len(entries) == 1800 and entries == sorted(entries, key=lambda entry: entry["at"])
    for writer in writers:
        assert [entry["number"] for entry in entries if entry["pid"] == writer.pid] == list(range(300)), "in its own order"


def test_the_verdict_of_the_stand_in_is_spec_bs_words():
    """What the fake says is what an arm link can say: codes of spec B's own table."""
    from edubotics_boardproto import codes

    names = {code.name for code in codes.CODES} | {"ok"}
    assert {station_children.FOUND["follower_code"], station_children.FOUND["leader_code"],
            supervisor.Verdict("ok").leader_code} <= names
    assert json.loads(json.dumps(station_children.FOUND)) == station_children.FOUND
