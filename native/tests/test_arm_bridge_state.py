# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""``/joint_states``: one message per whole reading, stamped with the engine's own time (spec C, C4-09, acceptance 7; SPEC-B
§8.7)."""

from __future__ import annotations

from pathlib import Path
import sys
import time

import pytest

TOOLS = Path(__file__).resolve().parent / "tools"
sys.path[:0] = [str(TOOLS), *(str(TOOLS.parents[1] / name) for name in ("protocol", "armlink", "engine"))]

pytestmark = pytest.mark.stack
START = [0.0, 0.9, 0.9, 0.0, 0.0, 0.3]


@pytest.fixture
def readings():
    import bridge_rig  # noqa: F401  (the shim first)
    from edubotics_robot.arm_bridge.link_iface import LinkState, Sample
    from edubotics_robot.arm_bridge.readings import Readings

    class Fed(Readings):
        """Fed by hand: ``arrival`` and ``board`` in seconds."""

        def __init__(self) -> None:
            super().__init__()
            self.stamps: list = []
            self._publish = lambda message: self.stamps.append(message.header.stamp.sec + message.header.stamp.nanosec * 1e-9)

        def feed(self, arrival: float, board: float, boot_id: int = 1) -> float:
            self.on_sample(Sample(arrival, board, boot_id, "hold", True, True, frozenset(), (0.0,) * 6, (0.0,) * 6, (0.0,) * 6))
            return self.stamps[-1]

        def link(self, follower: str) -> None:
            self.on_link_state(LinkState(follower, "absent", "ok"))

        def run(self, begun: float, board: float, count: int = 100, boot_id: int = 1) -> None:
            for number in range(count):
                self.feed(begun + number / 100, board + number / 100, boot_id)
    return Fed()


def test_the_stamp_is_the_engine_s_time_and_keeps_the_board_s_spacing(readings):
    readings.run(1000.0, 5.0)
    assert readings.stamps[-1] == pytest.approx(1000.99, abs=1e-6)
    burst = [readings.feed(1001.5, 6.0 + number / 100) for number in range(50)]      # half a second late, all at once
    assert [b - a for a, b in zip(burst, burst[1:])] == pytest.approx([0.01] * 49, abs=1e-6)
    assert burst == pytest.approx([1001.0 + number / 100 for number in range(50)], abs=1e-6)
    assert all(a <= b for a, b in zip(readings.stamps, readings.stamps[1:]))


@pytest.mark.parametrize("what", ["another boot", "a board time that went back", "the link away and back"])
def test_a_board_that_begins_anew_gets_a_new_map(readings, what):
    """Each by a small step, which the old map would have taken for a reading that is late."""
    readings.run(1000.0, 50.0)
    if what == "the link away and back":
        readings.link("lost")
        readings.link("ok")
    arrival, board = (1001.0, 50.7) if what == "a board time that went back" else (1001.5, 51.2)
    assert readings.feed(arrival, board, boot_id=2 if what == "another boot" else 1) == pytest.approx(arrival)


def test_nothing_else_makes_a_new_map(readings, monkeypatch):
    from edubotics_robot.arm_bridge import readings as module

    made: list = []
    monkeypatch.setattr(module, "ClockMap", lambda whole=module.ClockMap: made.append(1) or whole())
    readings.link("ok")
    readings.run(1000.0, 50.0)
    readings.link("ok")                          # the leader came, the follower stayed
    readings.run(1001.0, 51.0)
    readings.feed(1010.0, 60.0)
    assert made == []
    readings.link("connecting")
    readings.link("ok")
    assert made == [1]


def test_on_the_wire_it_is_the_driver_s_message(readings):
    from bridge_rig import NAMES, Rig
    import fake_link

    with Rig(fake_link.FakeLink(START)) as rig:
        rig.ready()
        time.sleep(1.0)
        rig.link.say("boot")                     # the event alone changes nothing about the time
        time.sleep(0.3)
        joints = rig.joints[-60:]
        assert [list(said.name) for _, said in joints] == [NAMES] * len(joints)
        assert list(joints[-1][1].position) == pytest.approx(START)
        assert (len(joints[-1][1].velocity), len(joints[-1][1].effort)) == (6, 6)
        stamps = [(heard, said.header.stamp.sec + said.header.stamp.nanosec * 1e-9) for heard, said in joints]
        assert all(0 <= heard - stamp < 0.25 for heard, stamp in stamps)
        assert all(a[1] <= b[1] for a, b in zip(stamps, stamps[1:]))


def test_what_the_link_holds_back_is_a_gap_and_a_number(monkeypatch):
    from bridge_rig import Rig
    import fake_link
    from edubotics_robot.arm_bridge import bridge

    lines: list = []
    monkeypatch.setattr(bridge._LOGGER, "warning", lines.append)
    with Rig(fake_link.FakeLink(START)) as rig:
        rig.ready()
        rig.link.sampling = False
        time.sleep(0.05)
        heard = len(rig.joints)
        time.sleep(1.2)
        assert len(rig.joints) == heard
        row = rig.row(torqued=None)              # of an arm nobody reads nobody knows
        assert row["partial_samples"] > 50
        assert rig.link.partial_samples() - row["partial_samples"] < 150
        assert sum("missed a servo" in line for line in lines) == 1
