# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""How heavy the arm is for its own shoulder (``shoulder_load.py``), whole, on arms that weigh what they are told to; and whether a bag was on
the claw, by the loads of RG-H1's holds."""

import contextlib
import io
import unittest

from native_bench_arms import ArmCase, lying, v1

import rg_h1_hold_home as rg
import shoulder_load as sl
from lib import bench_arm, bench_bus, driver_ast, records


class Shoulder(ArmCase):
    def arm(self, shape):
        self.bus = v1(shape, present=lying())
        time_module = self.bus.clock.time_module()
        bus = bench_bus.open_bus("sim", fb=driver_ast.load_bus(time_module), serial_factory=self.bus.serial_factory())
        self.addCleanup(bus.close)
        return bench_arm.BenchArm(bus, time_module=time_module, say=lambda *_: None)

    def feels(self, shape, ask=lambda q: "nod" if "Type nod" in q else "limp"):
        """(the summary, the newest record) of a run on an arm of ``shape``."""
        args = self.args(port="COM6")
        with contextlib.redirect_stdout(io.StringIO()) as said:
            summary = sl.run(self.arm(shape), args, "2026-12-24T00:00:00Z", ask=ask)
        self.said, self.records_dir = said.getvalue(), args.records_dir
        return summary, records.load(args.records_dir)[-1]

    def test_the_weight_is_found_whatever_the_gears_hold(self):
        """To 2 per cent, for gears that hold up to a third of what gravity asks there, and for an arm that hangs low."""
        for shape, times in (({}, 1.0), ({"weight": 1.5}, 1.5), ({"weight": 1.3, "sag": 2.4}, 1.3), ({"stick": 7000.0, "slide": 5000.0}, 1.0),
                             ({"stick": 20000.0, "slide": 12000.0, "weight": 1.2}, 1.2), ("sagging, stiff gears", 1.0)):
            with self.subTest(shape=shape):
                summary, doc = self.feels(shape)
                self.assertAlmostEqual(summary["times_the_drawing"], times, delta=0.02 * times, msg=summary)
                self.assertGreater(summary["lifted_permille"], summary["let_down_permille"], "what was lifted gives the servo more to do")
                self.assertEqual(doc["verdict_by_script"], "no_bar")
                found = sl.newest([dict(doc, older=None)], doc["rig"]["arm_serial"])
                self.assertEqual((found.times, found.line), (summary["times_the_drawing"], sl.current_line()))
                self.assertEqual([self.bus.torque(sid) for sid in range(1, 7)], [0] * 6, "it was let go by its word")

    def test_a_low_supply_is_reckoned_in(self):
        """At 11 V the same torque takes a tenth more of the output. (The simulator's register knows nothing of that: the answer is its share.)"""
        self.assertAlmostEqual(self.feels("weak supply")[0]["times_the_drawing"], 11 / 12, delta=0.02)

    def test_an_arm_that_something_carries_gives_no_answer(self):
        summary, doc = self.feels({"weight": 0.2})
        self.assertIn("something carries the arm", summary["not_run"]["the load"])
        self.assertFalse(records.whole(doc))
        self.assertIsNone(sl.newest([dict(doc, older=None)], doc["rig"]["arm_serial"]), "and nothing that stretches out runs on it")

    def test_ctrl_c_leaves_the_arm_and_a_record_that_answers_nothing(self):
        def ends(question):
            if "Type nod" in question:
                self.bus.clock.at = None
                real = self.bus._integrate                  # noqa: SLF001

                def integrate(t_us):
                    if t_us > 12_000_000:
                        self.bus._integrate = real          # noqa: SLF001
                        raise KeyboardInterrupt
                    real(t_us)
                self.bus._integrate = integrate             # noqa: SLF001
                return "nod"
            self.fail(question)
        args = self.args(port="COM6")
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(KeyboardInterrupt):
            sl.run(self.arm({}), args, "2026-12-24T00:00:00Z", ask=ends)
        doc = records.load(args.records_dir)[-1]
        self.assertEqual((doc["summary"]["ended_by"], records.whole(doc)), ("Ctrl+C", False))
        self.assertEqual([self.bus.torque(sid) for sid in range(1, 7)], [1] * 6, "nobody let it go")

    def test_the_rule(self):
        """A hold stays within the rated torque, a motion on average (root of the mean square) and under the stop rule at its hardest."""
        def of(times, friction=10.0):
            return sl.Shoulder(times, friction, 576.0, "x")
        far = [sl.asked([[(list(rg.FAR), 0.0)]])]
        self.assertAlmostEqual(far[0][0][1], 1.28, delta=0.01)
        self.assertIsNone(sl.refusal(of(1.22), far))
        self.assertIn("1.57 is its rated torque", sl.refusal(of(1.23), far))
        self.assertIsNone(sl.refusal(of(1.09), far, 50.0))
        self.assertIsNotNone(sl.refusal(of(1.10), far, 50.0), "the bag weighs what it weighs, however heavy the arm")
        self.assertIsNotNone(sl.refusal(of(1.0), far, 100.0), "100 g at the far reach: the case the plan leaves out")
        home = list(rg.HOLD_POSES["home"])
        swing = [sl.asked([[(home, 0.0), (list(rg.FAR), 1.0), (home, 2.0)]])]
        self.assertIsNone(sl.refusal(of(1.5), swing), "it is at the far reach for a moment")
        self.assertIn("the stop rule is at 58 %", sl.refusal(of(1.5, friction=250.0), swing))
        self.assertAlmostEqual(sl.current_line() * 4.2 / 1000, 1.81, delta=0.01, msg="RG-H1 stops at that current; the servo trips at 2.0 A")

    def test_the_pose_is_come_to_from_both_sides(self):
        """The announcement's paths are the ones it goes: down onto „stretched" and up onto it."""
        claw = sl.announcement(None).claw
        self.assertLessEqual(claw.m_s, 0.5)
        self.assertLess(claw.out_cm, 45)
        self.assertGreater(sl.beside(1)[1], sl.STRETCHED[1])
        self.assertGreater(sl.drawn_nm(sl.beside(1)), sl.drawn_nm(), "farther forward is farther down")


class Bag(unittest.TestCase):
    """``not_as_said`` on records whose loads are what RG-H1 writes for a bag that is there, or is not."""

    def docs(self, *holds, times=1.0):
        from native_bench_hat import SHOULDER, loads_of  # noqa: PLC0415
        out = [{"gate": "SHOULDER", "summary": dict(SHOULDER, times_the_drawing=times), "parameters": {}, "verdict_by_script": "no_bar"}]
        for pose, said, really in holds:
            out.append({"gate": "RG-H1", "summary": {"whole": loads_of(rg.HOLD_POSES[pose], really, times)}, "verdict_by_script": "pass",
                        "parameters": {"part": "hold", "payload_g": said, "pose": {"name": pose, "arm_rad": list(rg.HOLD_POSES[pose])}}})
        return [dict(d, record_id=str(k), older=None, rig={"arm_serial": "A"}) for k, d in enumerate(out)]

    def said(self, *holds, **more):
        docs = self.docs(*holds, **more)
        return sl.not_as_said(docs, "A", docs[-1])

    def test_a_bag_shows_in_the_loads(self):
        for pose in rg.HOLD_POSES:
            for times in (0.8, 1.0, 1.6):
                for grams in (20.0, 50.0, 100.0):
                    with self.subTest(pose=pose, grams=grams, times=times):
                        self.assertIsNone(self.said((pose, 0.0, 0.0), (pose, grams, grams), times=times))
                        said = self.said((pose, 0.0, 0.0), (pose, grams, 0.0), times=times)
                        self.assertEqual(said is None, grams == 20.0, "20 g are too light to be told from the encoder's steps")

    def test_the_wrong_bag_and_a_bag_left_on(self):
        for pose, said, really in (("stretched", 50.0, 100.0), ("stretched", 100.0, 50.0), ("home", 20.0, 100.0), ("stretched", 20.0, 100.0), ("far", 20.0, 100.0)):
            with self.subTest(pose=pose, said=said, really=really):
                self.assertIn("was that bag on the claw", self.said((pose, 0.0, 0.0), (pose, said, really)))
        for times in (0.8, 1.0, 1.6):
            self.assertIn("was a bag still on the claw", self.said(("far", 0.0, 100.0), times=times))
            self.assertIsNone(self.said(("far", 0.0, 0.0), times=times))
        self.assertIn("was not held before", self.said(("far", 50.0, 50.0)))


class Written(ArmCase):
    def test_rg_h1_writes_the_loads_it_is_asked_for(self):
        """Its own record of a hold carries the mean loads (``_stats``), or no bag could be seen."""
        row = [0.0, 3, 1, 114, 30, 0, 200.0, -150, 1]
        self.assertEqual(rg._stats([row, [0.5, *row[1:]]], float("inf"), 2)["3"]["mean_load_permille"], 142.5)      # noqa: SLF001
        self.assertIsNone(rg._stats([], float("inf"), 0)["3"]["mean_load_permille"])                                # noqa: SLF001


if __name__ == "__main__":
    unittest.main()
