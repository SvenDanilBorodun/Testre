# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Every servo's current, from a bench image through the arm link to ``on_currents``: a record for the bench that must cost
nothing else anything (``DIAG_CURRENTS``, ``I_CURRENTS``; the board's half is ``test_native_kernel_bench_image.TheCurrents``).
"""

from __future__ import annotations

import os
import sys
from types import SimpleNamespace
import unittest

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
for _p in (os.path.join(_REPO, "native", part) for part in ("protocol", "armlink", "devboard", os.path.join("firmware", "host"))):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import hostbuild  # noqa: E402
from edubotics_armlink import ipc  # noqa: E402
from edubotics_boardproto import arm_spec_gen as spec  # noqa: E402
from edubotics_boardproto import frame  # noqa: E402
from edubotics_devboard import softboard as S  # noqa: E402
from edubotics_devboard import teleop_rig as T  # noqa: E402


class FromTheBoardToTheCallback(unittest.TestCase):
    def rig(self, variant):
        hostbuild.need_compiler(self)
        rig = T.TeleopRig(sb_kw={"variant": variant})
        self.addCleanup(rig.close)
        rig.currents = []
        rig.engine.on_currents = rig.currents.append
        rig.followers.clear()
        rig.events.clear()                                      # the boot of the start
        return rig

    def test_one_for_every_follower_sample(self):
        rig = self.rig(S.BENCH)
        rig.run_for(0.5)
        rig.bus.drop_replies(3, count=1, addr=56)
        rig.run_for(0.5)
        by_cycle = {c.cycle: c for c in rig.currents}
        self.assertGreater(len(rig.followers), 95)
        for sample in rig.followers[:-1]:
            own = by_cycle[sample.cycle]
            self.assertEqual(own.board_us, sample.board_us)
            self.assertGreaterEqual(own.arrival_mono_ns, sample.arrival_mono_ns)
        sent = {f["cycle"]: f["current"] for _t, n, f, _s in rig.sb.received() if n == "DIAG_CURRENTS"}
        self.assertEqual({c.cycle: [spec.CURRENT_UNREAD if v is None else v for v in c.current] for c in rig.currents},
                         {cycle: sent[cycle] for cycle in by_cycle})
        self.assertEqual([[v is None for v in c.current] for c in rig.currents if None in c.current],
                         [[False, False, True, True, True, True]], "unread is None: nobody calculates with it")
        self.assertTrue(any(v for c in rig.currents for v in c.current), "the arm holds itself: not all zero")

    def test_a_product_image_sends_none_and_nobody_minds(self):
        rig = self.rig(S.PROD)
        rig.run_for(0.5)
        self.assertGreater(len(rig.followers), 45)
        self.assertEqual((rig.currents, rig.events), ([], []))

    def test_one_that_is_lost_disturbs_nobody(self):
        """Lost on the serial line; and a type that this build's client does not know, as an older one meets them."""
        rig = self.rig(S.BENCH)
        rig.run_for(0.2)
        client, lost = rig.board, []
        deliver = client._on_frame                              # noqa: SLF001 - the frame that never came

        def lossy(name, fields, arrival_ns):
            if name == "DIAG_CURRENTS" and not lost:
                lost.append(fields["cycle"])
                return
            deliver(name, fields, arrival_ns)
        client._on_frame = lossy                                # noqa: SLF001
        rig.armlink_end.send_bytes(frame.encode_ipc(frame.Packet(0xFE, b"\0" * 8)))
        states = len(rig.link_states)
        rig.run_for(0.3)
        cycles, own = [s.cycle for s in rig.followers], {c.cycle for c in rig.currents}
        self.assertEqual(cycles, list(range(cycles[0], cycles[-1] + 1)))
        self.assertEqual(len(lost), 1)
        self.assertEqual(set(cycles[:-1]) - own, set(lost))
        self.assertEqual((len(rig.link_states), rig.events), (states, []))


class ThroughASlowPipe(unittest.TestCase):
    """The arm link's queue as its sender empties it, so many messages a cycle: with the currents and without them."""

    def left_at(self, a_cycle: float, with_currents: bool, cycles: int = 600, capacity: int = 200):
        out, left, currents = ipc.Outbound(capacity, SimpleNamespace(monotonic_ns=lambda: 0)), [], 0
        for cycle in range(cycles):
            out.put("I_FOLLOWER", {"cycle": cycle})
            if with_currents:
                out.put("I_CURRENTS", {"cycle": cycle})
            out.put("I_LEADER", {"seq": cycle})
            for _ in range(int((cycle + 1) * a_cycle) - int(cycle * a_cycle)):
                if (taken := self.taken(out)) is None:
                    break
                if taken[0] == "I_CURRENTS":
                    currents += 1
                else:
                    left.append((cycle, *taken))
        return left, out.stats["dropped"], out.stats["overflow_events"], currents

    @staticmethod
    def taken(out):
        """What the sender takes next, unencoded."""
        encode, ipc.encode = ipc.encode, lambda name, fields, seq=0: (name, tuple(sorted(fields.items()))[0])
        try:
            return out.take(0)
        finally:
            ipc.encode = encode

    def test_no_other_message_leaves_later_or_is_dropped(self):
        for a_cycle in (0.5, 1.0, 1.9, 2.0, 2.5, 4.0):
            with self.subTest(messages_a_cycle=a_cycle):
                without, with_them = self.left_at(a_cycle, False), self.left_at(a_cycle, True)
                self.assertEqual(with_them[:3], without[:3])
                self.assertEqual(with_them[3] > 0, a_cycle > 2.0, "currents take only what is left over")

    def test_the_newest_second_of_them_waits_and_holds_no_end_up(self):
        out = ipc.Outbound()
        for cycle in range(500):
            out.put("I_CURRENTS", {"cycle": cycle})
        self.assertTrue(out.idle())
        kept = []
        while (taken := self.taken(out)) is not None:
            kept.append(taken[1][1])
        self.assertEqual(kept, list(range(500 - ipc.CURRENTS_KEPT, 500)))


if __name__ == "__main__":
    unittest.main()
