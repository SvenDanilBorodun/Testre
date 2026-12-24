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
sys.path[:0] = [str(TOOLS), str(REPO / "native" / "protocol")]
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
        there = time.monotonic()
        assert not beats(link), "the bridge's node was there, the server's not"
        rig.until(lambda: beats(link))
        begun = time.monotonic()
        time.sleep(3.0)
        sent = beats(link, begun)
        assert 18 <= len(sent) / 3.0 <= 22, len(sent)
        assert beats(link)[0].at >= there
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
        time.sleep(1.2)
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
