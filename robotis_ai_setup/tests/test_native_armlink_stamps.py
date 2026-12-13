# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The stamps and the order of what the arm link forwards (spec B, B14 acceptance 3b; main spec §8.3, §8.7;
FX-A6, FX-E2, FX-E4).

Every sample is stamped at its source, outside the engine: a follower sample carries ``board_us`` and the arm link's
``arrival_mono_ns`` (the transport's stamp of the read that completed it), so a backlog the engine receives late
keeps its true spacing through today's ``ClockMap`` (loaded from the server package through ``reference_paths``). The
arm link's outbound queue never blocks a reader or the relay: when the engine stops reading, the newest ≥ 5 s wait
in order and the oldest are dropped, counted in ``I_HEALTH.ipc_dropped``, with one ``ipc_overflow`` per episode. A
STATE with a servo missing never reaches the engine; ``I_HEALTH.partial_samples`` counts it. A board reset is
announced by EVENT ``boot`` before the first sample of the new ``boot_id``.
"""

from __future__ import annotations

import importlib.util
import os
import sys
import unittest

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
for _p in (os.path.join(_REPO, "native", "devboard"), os.path.join(_REPO, "native", "protocol"),
           os.path.join(_REPO, "native", "armlink"), os.path.join(_REPO, "native", "firmware", "host")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import hostbuild  # noqa: E402
import reference_paths  # noqa: E402
from edubotics_armlink import ipc  # noqa: E402
from edubotics_devboard import teleop_rig as TR  # noqa: E402


def capture_timeline():
    """Today's ``capture_timeline`` (the server package's), by path (main spec §8.8)."""
    path = reference_paths.abspath(reference_paths.CAPTURE_TIMELINE)
    spec = importlib.util.spec_from_file_location("_capture_timeline_b14", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class RigCase(unittest.TestCase):
    def setUp(self):
        hostbuild.need_compiler(self)

    def rig(self, **kw):
        rig = TR.TeleopRig(**kw)
        self.addCleanup(rig.close)
        return rig


class BacklogSpacing(RigCase):
    def test_paused_engine_keeps_true_spacing(self):
        rig = self.rig()
        rig.run_for(0.3)
        start = len(rig.followers)
        rig.engine_paused = True                            # the engine does not read for 3.0 s
        rig.run_for(3.0)
        self.assertEqual(len(rig.followers), start, "nothing reached the paused engine")
        rig.engine_paused = False
        rig.run_for(0.05)
        backlog = rig.followers[start:]
        self.assertGreater(len(backlog), 290)
        received = [s.arrival_mono_ns for s in backlog]
        self.assertGreater(max(received) - min(received), 2.5e9, "stamped when read, not when the engine read")
        clock_map = capture_timeline().ClockMap()
        mapped = [clock_map.map(s.arrival_mono_ns / 1e9, s.board_us / 1e6) for s in backlog]
        spacings = [(b - a) * 1e3 for a, b in zip(mapped, mapped[1:])]
        self.assertTrue(all(9.0 <= d <= 11.0 for d in spacings), (min(spacings), max(spacings)))


class Outbound(RigCase):
    def test_six_second_pause(self):
        rig = self.rig()
        self.assertTrue(rig.activate_teleop().ok)           # 100 Hz follower + 100 Hz leader + 10 Hz health
        rig.run_for(0.3)
        first, leaders = len(rig.followers), len(rig.leaders)
        setpoints = len(rig.board_frames("SETPOINT"))
        rig.engine_paused = True                            # the engine stops reading; its heartbeats go on
        paused_board_us = rig.latest_state()["board_us"]
        rig.bus.force_status_bits(2, 0x01)                  # a board event at the very start of the backlog
        rig.run_for(6.0)
        relayed = len(rig.board_frames("SETPOINT")) - setpoints
        self.assertGreater(relayed, 590, "the relay never blocked")
        self.assertEqual(rig.teleop_state(), ("on", "ok"))
        self.assertEqual(len(rig.link.outbound), rig.link.outbound.capacity, "the queue is full, never beyond")
        rig.engine_paused = False
        rig.run_for(0.1)
        backlog = rig.followers[first:]
        stamps = [s.board_us for s in backlog]
        self.assertEqual(stamps, sorted(stamps), "in order")
        span_s = (stamps[-1] - stamps[0]) / 1e6
        self.assertGreater(span_s, 5.0, "the newest ≥ 5 s arrive")
        gaps = [(b - a) / 1e3 for a, b in zip(stamps, stamps[1:])]
        self.assertTrue(all(abs(g - 10.0) <= 1.0 for g in gaps), "with their spacing")
        dropped = rig.link.outbound.stats["dropped"]
        self.assertGreater(dropped, 0)
        self.assertEqual(sum(h.ipc_dropped for h in rig.healths), dropped, "every drop counted in I_HEALTH")
        opening = [e for e in rig.events if e.code == "status_bits" and e.board_us < paused_board_us + 100_000]
        self.assertEqual(len(opening), 1, "an event is never dropped, not even the backlog's oldest")
        overflow = [e for e in rig.events if e.code == "ipc_overflow"]
        self.assertEqual(len(overflow), 1, "one ipc_overflow per episode")
        self.assertEqual(overflow[0].source, "armlink")
        lost_follower = (backlog[0].board_us - rig.followers[first - 1].board_us) / 1e4 - 1
        lost_leader = len(rig.leaders) - leaders
        self.assertGreater(lost_follower, 0, "the oldest samples are the ones dropped")
        self.assertGreater(lost_leader, 500)


class Partial(RigCase):
    def test_partial_reads_are_not_delivered(self):
        rig = self.rig()
        rig.run_for(0.3)
        followers, healths = len(rig.followers), len(rig.healths)
        partial_before = rig.link.outbound.stats["partial_samples"]
        rig.bus.set_silent(4, True)                          # servo 4 missing for 0.5 s
        rig.run_for(0.5)
        rig.bus.set_silent(4, False)
        rig.run_for(0.3)
        missed = rig.link.outbound.stats["partial_samples"] - partial_before
        self.assertGreater(missed, 40)
        delivered = rig.followers[followers:]
        self.assertTrue(all(s.missed_mask == 0 for s in delivered))
        boards = [s.board_us for s in rig.followers[followers - 1:]]
        gaps = [(b - a) / 1e3 for a, b in zip(boards, boards[1:])]
        self.assertGreaterEqual(max(gaps), 480.0, "no on_follower at all while the servo was missing")
        self.assertEqual(sum(h.partial_samples for h in rig.healths[healths:]), missed)
        self.assertEqual(rig.engine.stats()["partial_samples"], rig.link.outbound.stats["partial_samples"])


class Boot(RigCase):
    def test_new_boot_id_resets_and_orders(self):
        rig = self.rig()
        order = []
        rig.engine.on_follower = lambda s: order.append(("sample", s.boot_id))
        rig.engine.on_event = lambda e: order.append(("boot", None)) if e.code == "boot" else None
        rig.run_for(0.3)
        old = rig.board.session.boot_id
        rig.sb.reset(reason=1)
        rig.run_until(lambda: any(k == "sample" and b not in (None, old) for k, b in order), limit_s=5.0)
        new = rig.board.session.boot_id
        self.assertNotEqual(new, old)
        first_new = next(i for i, (k, b) in enumerate(order) if k == "sample" and b == new)
        self.assertIn(("boot", None), order[:first_new])
        last_old = max(i for i, (k, b) in enumerate(order) if k == "sample" and b == old)
        self.assertTrue(any(k == "boot" for k, _b in order[last_old:first_new]), "boot between the two epochs")

    def test_the_first_session_has_its_boot_before_its_first_sample(self):
        rig = self.rig()
        self.assertEqual(rig.events[0].code, "boot", "the engine hears the board's boot before anything else")
        self.assertEqual(rig.followers[0].boot_id, rig.board.session.boot_id)


class Codec(unittest.TestCase):
    def test_traj_carries_every_position(self):
        names = ["joint1", "RL_joint"]
        points = [(0.1, [0.1, 0.2, 0.3, float("nan")]), (-0.5, [])]
        flags, purpose, got_names, got = ipc.decode_traj(ipc.encode_traj(names, points, 0, 1))
        self.assertEqual((flags, purpose, got_names), (0, 1, names))
        self.assertEqual(got[0][1][:3], [0.1, 0.2, 0.3])
        self.assertNotEqual(got[0][1][3], got[0][1][3], "a NaN beyond the names travels: the arm link refuses it")
        self.assertEqual(got[1], (-0.5, []))

    def test_a_name_that_cannot_be_a_joint_travels_as_no_joint(self):
        _f, _p, names, _pts = ipc.decode_traj(ipc.encode_traj(["Gelenk_ä", "x" * 40, "joint2"], [(0.0, [1, 2, 3])]))
        self.assertEqual(names, ["", "", "joint2"])

    def test_the_payload_size_matches_the_rails_bound(self):
        names, points = ["joint1", "joint2"], [(0.01 * k, [0.1] * 6) for k in range(50)]
        body = ipc.encode("I_REQUEST", {"req": 7, "op": ipc.OPS["traj"], "op_payload": ipc.encode_traj(names, points)})
        self.assertEqual(len(body) - 12, TR.K.R.ipc_payload_size(names, points))


if __name__ == "__main__":
    unittest.main()
