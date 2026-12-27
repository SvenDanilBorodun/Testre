# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The number of the board's stops on its way through the arm link (spec B, B11; appendix protocol §2, §3.8).

The engine names the number of the reading it judged. The arm link hands it to the board as it came: it knows of a STOP
before the engine does, and a newer number of its own would vouch for an order that was given without knowing of it. The world
is ``teleop_rig``'s, on one injected clock: the real client, the arm link's core, the soft board and its servos."""

from __future__ import annotations

import os
import random
import sys
import unittest
from unittest import mock

_TESTS = os.path.dirname(os.path.abspath(__file__))
_REPO = os.path.abspath(os.path.join(_TESTS, "..", ".."))
for _p in (os.path.join(_REPO, "native", "devboard"), os.path.join(_REPO, "native", "protocol"),
           os.path.join(_REPO, "native", "armlink"), os.path.join(_REPO, "native", "firmware", "host")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import hostbuild  # noqa: E402
from edubotics_armlink import board_client as bc  # noqa: E402
from edubotics_armlink import client  # noqa: E402
from edubotics_boardproto import _generated as G  # noqa: E402
from edubotics_boardproto import arm_spec_gen as spec  # noqa: E402
from edubotics_boardproto import texts_de  # noqa: E402
from edubotics_devboard import softboard as S  # noqa: E402
from edubotics_devboard import teleop_rig as TR  # noqa: E402

NAMES = list(spec.JOINT_NAMES)
POSE = TR.POSE
THERE = [POSE[0] + 0.3, *POSE[1:]]
STOP_KEY = S.LATCH["stop_key"]
SENTENCE_DE = ("Der Arm hat inzwischen angehalten oder ist neu gestartet. Bitte auf der Startseite „Roboter aktivieren“ "
               "drücken.")


def path(seconds=0.5, points=5):
    return [(seconds * k / points, [a + (b - a) * k / points for a, b in zip(POSE, THERE)]) for k in range(points + 1)]


class Case(unittest.TestCase):
    def setUp(self):
        hostbuild.need_compiler(self)

    def rig(self, **kw):
        rig = TR.TeleopRig(**kw)
        self.addCleanup(rig.sb.close)
        return rig

    def prepared(self, **kw):
        rig = self.rig(**kw)
        self.assertTrue(rig.engine.teleop_prepare().result.ok)
        return rig

    @staticmethod
    def press(rig, seconds=0.06):
        """The BOOT key, down and up again, on the world's clock."""
        rig.sb.io0_low = True
        rig.after(seconds, lambda: setattr(rig.sb, "io0_low", False))

    @staticmethod
    def orders(engine, stops):
        """Every request that gives power or motion or clears a latch, by an engine that knows of ``stops``."""
        return {"energise": lambda: engine.energise(stops), "traj": lambda: engine.traj(NAMES, path(), stops=stops),
                "mode": lambda: engine.mode("setpoint", stops), "clear_latch": lambda: engine.clear_latch({"stop_key"}, stops),
                "teleop_on": lambda: engine.teleop_on(stops)}


class AsItCame(Case):
    FRAME = {"energise": "ENERGISE", "traj": "TRAJ", "mode": "MODE", "clear_latch": "CLEAR_LATCH", "teleop_on": "MODE"}

    def test_the_engines_number_and_no_other_goes_to_the_board(self):
        for op, frame_name in self.FRAME.items():
            rig = self.prepared()
            t, knew = rig.now_s(), rig.followers[-1].stops
            for number in (knew, 0xFFFFFFFF, 0):
                with self.subTest(op=op, number=number):
                    since = len(rig.board_frames(frame_name, since_s=t))
                    answer = self.orders(rig.engine, number)[op]()
                    frames = [f for _t, f in rig.board_frames(frame_name, since_s=t)[since:] if f.get("mode") != G.MODE_HOLD]
                    self.assertEqual({f["stops"] for f in frames}, {number})
                    self.assertEqual(answer.code, "ok" if number == knew else "stopped_since")
                    self.assertEqual(answer.sentence_de, "" if number == knew else SENTENCE_DE)
                rig.engine.mode("hold")
                self.assertTrue(rig.engine.teleop_prepare().result.ok)

    def test_every_frame_of_a_long_path_names_what_its_sender_knew(self):
        rig = self.rig(leader_pose=None)
        with mock.patch.object(bc.BoardClient, "_stops", property(lambda _s: 0, lambda _s, _v: None), create=True):    # its own: nobody's
            self.assertTrue(rig.engine.traj(NAMES, path(9.0, 260)).ok)
            rig.run_for(1.0)
        frames = [f for _t, f in rig.board_frames("TRAJ")]
        self.assertGreater(len(frames), 4)
        self.assertEqual({f["stops"] for f in frames}, {rig.followers[-1].stops})

    def test_a_request_without_one_goes_by_the_newest_sample(self):
        rig = self.rig(leader_pose=None)
        self.press(rig)
        rig.run_for(0.2)
        self.assertEqual(rig.engine.traj(NAMES, path()).code, "latched", "it knows of the STOP, and the latch holds the arm")
        self.assertTrue(rig.engine.clear_latch({"stop_key"}).ok)


class TheArmLinkKnowsFirst(Case):
    def test_an_engine_that_has_not_read_of_the_stop(self):
        """The pipe is not read for a moment: the board and the arm link know of the STOP, the engine does not."""
        for op in self.orders(None, 0):
            rig = self.prepared()
            if op == "clear_latch":                      # of a first STOP, which it has seen
                self.press(rig)
                rig.run_for(0.2)
            knew, writes = rig.followers[-1].stops, len(rig.goal_writes())
            rig.engine_paused = True
            self.press(rig)
            rig.run_for(0.2)
            self.assertNotEqual(rig.latest_state()["stops"], knew, "the arm link has read of it")
            rig.engine_paused = False
            with self.subTest(op=op):
                rig.raw_request(9001, op, self.payload(op, knew))
                self.assertTrue(rig.run_until(lambda: 9001 in rig.engine._replies, limit_s=3.0))          # noqa: SLF001
                # a start of the teleoperation the arm link refuses by itself: the latch has ended what was prepared
                self.assertEqual(rig.raw_reply(9001)[0], "teleop_prepare_stale" if op == "teleop_on" else "stopped_since")
                rig.run_for(0.5)
                self.assertEqual(rig.goal_writes()[writes:], [], "no servo was told anything")
                self.assertEqual((rig.sb.view()["state_name"], rig.latch_mask()), ("hold", STOP_KEY))

    @staticmethod
    def payload(op, stops):
        ipc = TR.ipc
        if op == "traj":
            return ipc.encode_traj(NAMES, path(), stops)
        value = {"mode": G.MODE_SETPOINT, "clear_latch": STOP_KEY}.get(op)
        return ipc.encode_op_fields(op, {"value": value, "stops": stops})

    def test_the_second_stop_while_the_clear_of_the_first_is_on_its_way(self):
        """The way to the board stands still for longer than the arm link waits, so its answer is „busy“, and the clear comes late."""
        for still_s in (0.15, 0.25, 0.6, 1.5):
            rig = self.rig(leader_pose=None)
            self.press(rig)
            rig.run_for(0.2)
            rig.hold_the_way(still_s)
            rig.after(0.05, lambda rig=rig: self.press(rig))
            rig.engine.clear_latch({"stop_key"})
            rig.run_for(still_s + 1.0)
            with self.subTest(still_s=still_s):
                self.assertTrue(rig.board_frames("CLEAR_LATCH"), "it did arrive")
                self.assertTrue(rig.latch_mask() & STOP_KEY, "the second STOP stands")
                writes = len(rig.goal_writes())
                self.assertFalse(rig.engine.traj(NAMES, path()).ok)
                rig.run_for(0.5)
                self.assertEqual(rig.goal_writes()[writes:], [])

    def test_a_stop_at_every_moment_of_a_start(self):
        """Between the two MODEs of a teleoperation's start and around them: whenever the key falls, nothing follows a leader
        after it. The leader stands a little away, so that following would show at the servos."""
        beside, seen = [POSE[0] + 0.1, *POSE[1:]], set()
        for at_ms in range(0, 60, 3):
            rig = self.prepared(leader_pose=beside)
            rig.sb.answer_late("MODE", 15_000)
            rig.after(at_ms / 1000, lambda rig=rig: self.press(rig, 0.3))
            answer = rig.engine.teleop_on()
            self.assertTrue(rig.run_until(lambda rig=rig: rig.latch_mask() & STOP_KEY, limit_s=1.0))
            rig.run_for(0.05)
            writes = len(rig.goal_writes())
            rig.run_for(0.6)
            seen.add(answer.code)
            with self.subTest(at_ms=at_ms, answer=answer.code):
                self.assertEqual(rig.goal_writes()[writes:], [])
                self.assertEqual((rig.sb.view()["state_name"], rig.latch_mask()), ("hold", STOP_KEY))
                self.assertIn(rig.teleop_state()[0], ("lost", "prepared"))
        self.assertIn("ok", seen, "one start was through before the key fell")
        self.assertGreater(len(seen), 1, "and one was not")


class TheBoardsOwnLook(Case):
    def test_its_refusal_names_the_joint_as_the_starts_look_does(self):
        rig = self.rig(energise=False)
        rig.bus.place(2, 60)
        rig.run_for(0.1)
        said = rig.engine.energise()
        self.assertEqual(said.code, "band")
        self.assertEqual(said.sentence_de, texts_de.sentence("band", sid=2, present=60, lo_exp=spec.WINDOWS[1][0], hi_exp=spec.WINDOWS[1][1]))
        rig.bus.place(2, 2465)
        rig.run_for(0.1)
        self.assertTrue(rig.engine.energise().ok)


    def test_a_joint_that_is_not_heard_gets_no_number(self):
        """STATE goes on telling where a servo stood that did not answer (``missed_mask`` names it). A sentence with that number sends the
        student to a joint that stands somewhere else by now."""
        rig = self.rig(energise=False)
        core = rig.link
        for code, words in (("band", "read"), ("edge", "read"), ("wrongway", "read_after_energise")):
            for missed in (0, 0b000010, 0b100000):
                state = core._state_any                                                             # noqa: SLF001
                with mock.patch.object(core, "_state_any", state._replace(fields=dict(state.fields, missed_mask=missed))):
                    said = client.sentence(code, core._refusal_params(code, 0b000010))              # noqa: SLF001
                number = str(state.fields["pos"][1])
                with self.subTest(code=code, missed=missed):
                    if missed & 0b000010:
                        self.assertEqual(said, texts_de.sentence(words, missing=[2]))
                        self.assertNotIn(number, said)
                    else:
                        self.assertIn(number, said)


class ALesson(Case):
    """A healthy lesson: paths, cloud runs, teleoperation, an arm let go and taken again, while servos lose answers and the arm
    link's process stands still for 0.3 to 0.85 s now and then. Nobody stops the arm, and nobody reads that somebody had."""

    def test_nobody_is_told_of_a_stop_that_was_none(self):
        said, stood = {}, 0
        for seed in range(4):
            rng, rig = random.Random(seed), self.rig()
            for _ in range(45):
                for sid in range(1, 7):
                    if rng.random() < 0.3:
                        rig.bus.drop_replies(sid, count=rng.randrange(1, 4))
                if rng.random() < 0.35:
                    rig.after(rng.random() * 0.4, lambda rig=rig, s=rng.uniform(0.3, 0.85): rig.stand_still(s))
                what = rng.choice(("path", "cloud", "teleop", "hands"))
                if what == "path":
                    self.keep(said, rig.engine.energise())
                    self.keep(said, rig.engine.traj(NAMES, path(rng.uniform(0.3, 1.0))))
                    rig.run_for(rng.uniform(0.1, 1.2))
                elif what == "cloud":
                    self.keep(said, rig.engine.mode("setpoint"))
                    rig.setpoint_hz, rig.setpoint_q = 30, list(rig.followers[-1].goal_rad)
                    rig.run_for(rng.uniform(0.1, 0.8))
                    rig.setpoint_hz = None
                    self.keep(said, rig.engine.mode("hold"))
                elif what == "teleop":
                    rig.set_leader_pose(rig.followers[-1].q_rad)
                    self.keep(said, rig.activate_teleop())
                    rig.run_for(rng.uniform(0.1, 0.8))
                    self.keep(said, rig.engine.teleop_off())
                else:
                    self.keep(said, rig.engine.torque_off())
                    rig.run_for(rng.uniform(0.05, 0.4))
                    self.keep(said, rig.engine.energise())
                rig.run_for(0.05)
                if rig.latch_mask():                                    # two standstills close together: a second without a word
                    latches = {name for name, bit in S.LATCH.items() if rig.latch_mask() & bit}
                    self.assertLessEqual(latches, {"link_lost", "teleop_lost", "setpoint_lost"}, (seed, latches))
                    rig.run_for(0.3)
                    self.keep(said, rig.engine.clear_latch(latches))
            stood += rig.stood_still
        self.assertNotIn("stopped_since", said, said)
        self.assertGreater(said["ok"], 300, said)
        self.assertGreater(stood, 25)

    @staticmethod
    def keep(said, answer):
        said[answer.code] = said.get(answer.code, 0) + 1


if __name__ == "__main__":
    unittest.main()
