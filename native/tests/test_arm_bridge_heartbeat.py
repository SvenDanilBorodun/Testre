# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The heartbeat says that a worker of the node ran and that its sensor loop turns, and nothing else sends one (spec C, C4-09,
acceptance 6; SPEC-B §8.5)."""

from __future__ import annotations

import ast
from pathlib import Path
import sys
import threading
import time

import pytest

TOOLS = Path(__file__).resolve().parent / "tools"
REPO = TOOLS.parents[2]
sys.path.insert(0, str(TOOLS))
import product_path  # noqa: E402,F401  (the app's roots)
import reference_paths  # noqa: E402

pytestmark = pytest.mark.stack


@pytest.fixture
def link():
    import fake_link

    return fake_link.FakeLink()


def beats(link, since: float = 0.0) -> list:
    return [call for call in list(link.calls) if call.what == "heartbeat" and call.at >= since]


def test_twenty_a_second_from_the_node_s_workers_and_never_before_the_node(link):
    from bridge_rig import Rig

    with Rig(link, node_after_s=0.6) as rig:
        rig.until(lambda: beats(link))
        begun = time.monotonic()
        time.sleep(3.0)
        sent = beats(link, begun)
        assert 18 <= len(sent) / 3.0 <= 22, len(sent)
        assert beats(link)[0].at >= rig.node_at, "the bridge's node was there for 0.6 s, the server's not"
        # the vendored executor names its pool's threads so
        assert all(call.thread.startswith("ThreadPoolExecutor") for call in sent), {call.thread for call in sent}
        assert all(0.0 <= call.given[0] < 0.25 for call in sent)


def test_no_heartbeat_once_the_sensor_stamp_is_a_quarter_second_old(link):
    from bridge_rig import Rig

    with Rig(link) as rig:
        rig.until(lambda: beats(link))
        rig.server.sees = False
        time.sleep(0.05)
        old = rig.server._sensor_alive_mono + 0.25
        time.sleep(1.0)
        assert [call for call in beats(link) if call.at > old + 0.02] == []
        assert max(call.given[0] for call in beats(link)) < 0.25
        rig.server.sees = True
        begun = time.monotonic()
        rig.until(lambda: beats(link, begun), 1.0)


def test_no_heartbeat_while_the_sensor_loop_never_turned(link):
    from bridge_rig import Rig

    with Rig(link) as rig:
        rig.server.sees = False
        rig.until(lambda: beats(link))
        rig.server._sensor_alive_mono = None
        time.sleep(0.1)
        begun = time.monotonic()
        time.sleep(0.5)
        assert beats(link, begun) == []


def test_a_gap_is_one_line_with_the_workers_that_were_busy(link, monkeypatch):
    from bridge_rig import Rig
    from edubotics_robot.arm_bridge import heartbeat

    lines: list = []
    monkeypatch.setattr(heartbeat._LOGGER, "warning", lines.append)
    with Rig(link) as rig:
        rig.until(lambda: beats(link))
        rig.server.sees = False
        time.sleep(1.5)                          # less the quarter of a second for which a reading is young enough
        rig.server.sees = True
        rig.until(lambda: lines)
        time.sleep(0.5)
        assert len(lines) == 1 and "no heartbeat for 1." in lines[0] and "workers" in lines[0]


def test_an_arm_link_that_is_gone_is_counted_and_nothing_else(link):
    from bridge_rig import Rig

    with Rig(link) as rig:
        rig.until(lambda: beats(link))
        link.die()
        rig.until(lambda: rig.bridge.heartbeat.lost > 5)
        assert not [what for what, _ in rig.asked() if what not in ("energise",)]


def test_the_heartbeats_end_with_the_context_whatever_the_node_still_does(link):
    """The host died, the station told the tier to end, and the node hangs in what it does last. Its heartbeats would keep
    the arm under power for ever; the board's own five minutes begin here."""
    from bridge_rig import Rig

    with Rig(link) as rig:
        rig.until(lambda: beats(link))
        rig.context.try_shutdown()
        time.sleep(0.2)
        begun = time.monotonic()
        assert threading.active_count() > 1
        time.sleep(1.0)
        assert beats(link, begun) == []


def test_the_node_still_stamps_every_turn_of_its_sensor_loop():
    """The bridge reads a private name of the node's."""
    tree = ast.parse(Path(reference_paths.abspath(reference_paths.SERVER_NODE)).read_text("utf-8"))
    loop = next(node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and node.name == "_sensor_loop")
    turn = next(node for node in loop.body if isinstance(node, ast.While))
    assert ast.unparse(turn.body[0]) == "self._sensor_alive_mono = time.monotonic()"
    assert "spin_once" in ast.unparse(turn.body[1])


# ── the real tier, on every system ───────────────────────────────────────────────────────────────────────────

# Where the node hangs at its stop, and a thread that holds the interpreter's lock, as a library in C can.
HANGS = "from edubotics_runtime.node import Node\nimport time\nhangs = [6]\nNode.destroy_node = lambda self: hangs and time.sleep(hangs.pop())"
STALLS = """
import ctypes, os, sys, threading, time
def stall():
    while not os.path.exists({order!r}):
        time.sleep(0.02)
    if sys.platform == "win32":
        ctypes.PyDLL("kernel32").Sleep({seconds} * 1000)
    else:
        ctypes.PyDLL(None).sleep({seconds})
threading.Thread(target=stall, daemon=True).start()
"""


@pytest.fixture
def counted(tmp_path):
    """The real robot tier and spec B's arm-link core without a board, which needs no compiler: it counts what comes."""
    import multiprocessing

    from edubotics_armlink import __main__ as process
    from edubotics_armlink import clock, link
    from real_tier import RealTier
    from test_robot_tier_boot import tier_environment

    class Counted:
        def __init__(self) -> None:
            self.came: list = []                 # when, on this PC's clock
            self.ended: list = []

        def start(self, before: str = "") -> RealTier:
            ours, theirs = multiprocessing.Pipe(duplex=True)
            core = link.ArmLink(theirs, clock=clock.SYSTEM)
            heard = core._on_heartbeat
            core._on_heartbeat = lambda arrival_ns: (self.came.append(time.monotonic()), heard(arrival_ns))
            core.attach_follower(None, None, "no_board")
            core.attach_leader(None)
            threading.Thread(target=lambda: self.ended.append(process.run(core, clock.SYSTEM)), daemon=True).start()
            self.tier = RealTier(ours, tier_environment(tmp_path), before=before).__enter__()
            return self.tier

        def flows(self) -> None:
            """Twenty a second, for two seconds."""
            self.tier.until(lambda: self.came)
            begun = time.monotonic()
            time.sleep(2.0)
            assert 15 <= sum(at >= begun for at in self.came) / 2.0 <= 25

        def last_after(self, moment: float, within_s: float) -> float:
            """How long after ``moment`` the last one came, once ``within_s`` are over."""
            time.sleep(max(0.0, moment + within_s - time.monotonic()))
            return max(self.came) - moment
    made = Counted()
    yield made
    made.tier.__exit__()


def test_the_heartbeats_of_the_real_tier_end_with_its_stop_although_its_node_hangs(counted):
    """The board lets go of the arm on its own time after the last one, so a node that hangs must not send any."""
    tier = counted.start(HANGS)
    counted.flows()
    at = time.monotonic()
    tier.parent.send("shutdown")
    assert counted.last_after(at, 3.0) < 0.5 and tier.process.poll() is None, "it hangs, and beats no more"


def test_the_heartbeats_of_a_tier_that_is_killed_end_and_its_arm_link_with_them(counted):
    tier = counted.start()
    counted.flows()
    at = time.monotonic()
    tier.dies()
    assert counted.last_after(at, 2.0) < 0.5
    end = time.monotonic() + 10
    while not counted.ended:
        assert time.monotonic() < end, "the arm link outlives its engine"
        time.sleep(0.01)
    assert counted.ended == [0]


def test_a_tier_whose_interpreter_stands_still_sends_nothing_and_catches_nothing_up(counted, tmp_path):
    """One library call that keeps the interpreter's lock stops every thread. Whoever would beat from another process, or
    send what was missed in one go, would tell the board of an engine that sees and hears nothing."""
    order = tmp_path / "stall"
    counted.start(STALLS.format(order=str(order), seconds=3))
    counted.flows()
    order.touch()
    time.sleep(4.5)
    came = sorted(counted.came)
    gap, began = max((b - a, a) for a, b in zip(came, came[1:]))
    assert 2.7 <= gap < 4.0
    after = [at for at in came if at > began + gap - 0.001]
    assert after[-1] - after[0] > 0.5 and len(after) <= (after[-1] - after[0]) * 25 + 2, "no burst"
