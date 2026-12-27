# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A PC that slept for a minute in the middle of a motion (spec C, C4-09, acceptance 17): its clock is a minute on, the board
got no heartbeat in that minute and stopped the arm."""

from __future__ import annotations

from pathlib import Path
import sys
import time

import pytest

TOOLS = Path(__file__).resolve().parent / "tools"
sys.path.insert(0, str(TOOLS))
import product_path  # noqa: E402,F401  (the app's roots)
from edubotics_boardproto import texts_de  # noqa: E402
from edubotics_robot import texts_de as ours  # noqa: E402

pytestmark = pytest.mark.stack
SLEPT_S = 60


@pytest.mark.parametrize("moving", [True, False])
def test_a_minute_that_is_gone_is_one_heartbeat_and_a_new_activation(monkeypatch, moving):
    from bridge_rig import Rig
    import fake_link

    with Rig(fake_link.FakeLink()) as rig:
        rig.ready()
        rig.activate()
        rig.until(lambda: rig.bridge.readings.newest.state == "moving") if moving else rig.state("active")
        rig.until(lambda: rig.bridge.holds())
        now, now_ns = time.monotonic, time.monotonic_ns
        monkeypatch.setattr(time, "monotonic", lambda: now() + SLEPT_S)
        monkeypatch.setattr(time, "monotonic_ns", lambda: now_ns() + SLEPT_S * 1_000_000_000)
        woke = time.monotonic()
        time.sleep(1.0)
        beats = [call.at - woke for call in rig.link.calls if call.what == "heartbeat" and call.at >= woke]
        assert 15 <= len(beats) <= 22, "the ones of this second, and none of the 1200 that are missing"
        assert sum(at < 0.1 for at in beats) <= 3, "the late one, and then the next ones in their time"
        if moving:
            assert rig.state("failed")["message"] == ours.over(texts_de.sentence("link_lost"))
            assert rig.link.latches == {"link_lost"}
        else:
            assert rig.states[-1]["state"] == "active", "an arm that only stands holds for five minutes"
        monkeypatch.undo()
