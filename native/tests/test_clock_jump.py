# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A PC that slept for a minute: its clock is a minute on. In the middle of a motion (spec C, C4-09, acceptance 17) the board got
no heartbeat in that minute and stopped the arm. In the middle of a take (C5-01, acceptance 10) the recorder does not make up for
that minute: it gives its frames up, and no burst of pictures goes to the encoder. How the session ends then is shown with every
process of the product in ``test_v1_records_end_to_end.py``."""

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


def test_the_recorder_does_not_make_up_for_a_minute_that_is_gone():
    """100 readings and 30 pictures a second before and after; the first tick after the minute, and the second after it."""
    import bridge_rig  # noqa: F401  (the shim first)
    from physical_ai_server.communication import capture_timeline, patience

    sampler = capture_timeline.GridSampler(30.0, ["scene"], True)
    waits = patience.Patience(sampler)
    integrity = capture_timeline.TakeIntegrity(["scene"], 30.0, leader_stamped=True)
    integrity.reset(101.0)

    def ring(every: float, now: float, keeps: int) -> list:
        """Nothing was read, and nobody saw anything, from 102 to 162."""
        moments = [100.0 + n * every for n in range(int((now - 100.0) / every))]
        return [(n, at, at, None) for n, at in enumerate(moments) if not 102.0 < at < 102.0 + SLEPT_S][-keeps:]
    decided: list = []
    ticks = [100.0 + n / 30 for n in range(61)] + [102.0 + SLEPT_S + n / 30 for n in range(30)]
    for now in ticks:
        decisions = sampler.decide_due(*waits.as_of(now, {"scene": ring(1 / 30, now, 64)}, ring(0.01, now, 256), ring(0.01, now, 256)))
        for decision in decisions:
            integrity.add(decision)
        decided.append(len(decisions))
    assert max(decided) <= capture_timeline.SlotSampler.MAX_SLOTS_PER_TICK
    late_s = patience.WAIT_MAX_S + sampler.delay + sampler.CATCHUP_MAX_S
    assert sum(decided[61:]) <= 30 * (1 + late_s), "this second's frames, and what the recorder waits for"
    assert sampler.lost >= (SLEPT_S - late_s) * 30 - 1
    assert integrity.gap_source() is not None, "and what it has of the take is not kept"
