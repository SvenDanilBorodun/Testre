# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What the board says of the arm's power, and when it looks at the arm itself (spec B, B11; appendix protocol §5.1, §5.3;
``D-20261225-the-board-looks-itself``), on the soft board against the simulated V1.

Whoever reads „limp“ takes hold of the arm, so ``torque_mask`` has a 0 only for a servo that was read as off. An arm the
board finds under power is taken over as at a start and never switched off: nobody may be holding it. And the board looks
where today's driver looks at every „Umgebung starten“ (``probe_bus``): at the servos when a limp arm's bus was silent or its
power was lost, at the joints before the first torque-on since. Never again after a student's own „off“ (owner,
``D-20261224-no-look-after-hand-guiding``). The judge is the servos' registers."""

from __future__ import annotations

import os
import random
import sys
import unittest

_TESTS = os.path.dirname(os.path.abspath(__file__))
_REPO = os.path.abspath(os.path.join(_TESTS, "..", ".."))
for _p in (_TESTS, os.path.join(_REPO, "native", "devboard"), os.path.join(_REPO, "native", "protocol"),
           os.path.join(_REPO, "native", "firmware", "host")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from edubotics_boardproto import arm_spec_gen as spec  # noqa: E402
from edubotics_devboard import feetech_sim as fs  # noqa: E402
from edubotics_devboard import softboard as S  # noqa: E402
from edubotics_devboard.rig import HOME, NAME_OF_CODE  # noqa: E402
from test_native_kernel_scenarios import ALL, KernelCase, tick_path  # noqa: E402

RESTART_HOLD = S.LATCH["restart_hold"]
SECOND = 1_000_000
PAST_ITS_END = 60                    # joint 2 ends at tick 4095 and reads 0, 1, 2 … behind it: 5.3 degrees


def on(bus):
    return [s.reg[40] for s in bus.servos]


def codes(r):
    return [NAME_OF_CODE[e["code"]] for e in r.events()]


class SilentBehindTheEnable(fs.Rule):
    """The servo's next two positions behind a torque-on get lost."""

    def __init__(self, sid):
        super().__init__()
        self.sid, self.left = sid, 0

    def on_packet(self, _sim, pkt):
        if pkt.instr == fs.SYNC_WRITE and pkt.params[0] == 40 and pkt.params[3] == 1:
            self.left = 2
        return False

    def on_reply(self, _sim, servo, pkt):
        if servo.id == self.sid and self.left and pkt.reads_register(56):
            self.left -= 1
            return "drop"
        return None


class LooksCase(KernelCase):
    def limp(self, pose=HOME, **kw):
        r = self.rig(fs.v1_arm(present=list(pose), gravity=False), **kw)
        r.cycles(2)
        r.session()
        r.run_us(50_000)
        return r

    @staticmethod
    def switched_over(r, does, seconds=3):
        """SW1 to the other side and back: somebody else has the servos meanwhile."""
        r.bus.connected = False
        r.run_us(int(seconds * SECOND / 2))
        does()
        r.run_us(int(seconds * SECOND / 2))
        r.bus.connected = True

    @staticmethod
    def twelve_volts_off(r, seconds=3, meanwhile=lambda: None):
        for servo in r.bus.servos:
            r.bus.set_silent(servo.id, True)
        r.run_us(seconds * SECOND)
        r.bus.brown_out()
        meanwhile()
        for servo in r.bus.servos:
            r.bus.set_silent(servo.id, False)


class WhatIsSaidOfThePower(LooksCase):
    def whole_states(self, r, since):
        return [f for f in r.states()[since:] if not f["missed_mask"]]

    def test_an_arm_that_another_program_left_standing(self):
        """Found on the bench on 24 December: STATE said 0 beside six servos that held."""
        for who, seconds in (((1, 2, 3, 4, 5, 6), 3), ((6,), 3), ((2, 3), 3), ((1, 2, 3, 4, 5, 6), 0.6), ((2, 3), 0.6)):
            r = self.limp()
            knew, since = r.last_state()["stops"], len(r.states())

            def another_program(r=r, who=who):
                for sid in who:
                    fs._hold(r.bus.servo(sid))                                                # noqa: SLF001
            self.switched_over(r, another_program, seconds)
            mark = r.mark()
            r.run_us(SECOND)
            if seconds < 1:                 # shorter than a silent bus takes: the health round finds it, a servo a cycle
                since = len(r.states()) - 80
            mask = sum(1 << sid - 1 for sid in who)
            with self.subTest(who=who, seconds=seconds):
                self.assertEqual({f["torque_mask"] for f in self.whole_states(r, since)}, {mask}, "from the first reading on")
                looks = [b for a, b in zip(r.states(), r.states()[1:]) if b["board_us"] - a["board_us"] > 100_000]
                self.assertTrue(looks)
                self.assertEqual({f["missed_mask"] for f in looks}, {ALL}, "what stands in a look's own STATE nobody has read just now")
                self.assertEqual(r.state, "hold" if mask == ALL else "mixed_torque")
                self.assertTrue(r.last_state()["latch_mask"] & RESTART_HOLD, "nothing moves it before an activation")
                self.assertEqual(r.writes(mark), [], "and nobody lets it fall")
                self.assertEqual(r.do("TRAJ", stops=knew, flags=0, purpose=0, start_at_us=0, points=[{"t_us": 0, "tick": list(HOME)}]), "stopped_since")
                self.assertEqual(r.h.hello(nonce=0x77)["torque_mask"], mask, "a new session hears the same")

    def test_a_start_beside_a_stiff_arm(self):
        r = self.rig(fs.v1_arm(present=HOME, torque=True))
        r.session()
        r.run_us(50_000)
        self.assertEqual({f["torque_mask"] for f in r.states()}, {ALL})

    def test_an_off_whose_answer_gets_lost(self):
        """The write or its read-back is lost once: it is asked again. A servo that never says so is told of as one that holds."""
        for what, loses in (("the write", lambda bus: bus.drop_instructions(count=1, instr=fs.SYNC_WRITE, addr=40)),
                            ("one answer", lambda bus: bus.drop_replies(3, count=1, addr=40)),
                            ("both", lambda bus: (bus.drop_replies(3, count=1, addr=40), bus.drop_instructions(count=1, instr=fs.SYNC_WRITE, addr=40)))):
            r = self.energised(fs.v1_arm(present=HOME, gravity=False))
            loses(r.bus)
            with self.subTest(lost=what):
                self.assertEqual(r.do("TORQUE_OFF", mask=ALL, reserved=0), "ok")
                r.cycles(1)
                self.assertEqual((on(r.bus), r.last_state()["torque_mask"]), ([0] * 6, 0))
        r = self.energised(fs.v1_arm(present=HOME, gravity=False))
        r.bus.ignore_writes(3, 40, count=None)
        rule = r.bus.drop_replies(3, count=None, addr=40)
        r.do("TORQUE_OFF", mask=ALL, reserved=0)
        r.run_us(300_000)
        self.assertEqual((on(r.bus), r.last_state()["torque_mask"]), ([0, 0, 1, 0, 0, 0], 0b000100))
        r.bus.rules.remove(rule)
        r.run_us(300_000)
        self.assertEqual(r.last_state()["torque_mask"], 0b000100, "and it says so itself now")

    def test_a_reading_is_as_old_as_its_older_half(self):
        """HEALTH's age is of the torque AND of the temperature: a servo that answers for one of them keeps its old word, not a young one."""
        for lost in (40, 62):
            r = self.limp()
            r.bus.drop_replies(3, count=None, addr=lost)
            r.run_us(SECOND)
            ages = [s["age_cycles"] for s in r.h.named("HEALTH")[-1]["servos"]]
            with self.subTest(lost=lost):
                self.assertGreater(ages.pop(2), 90)
                self.assertLess(max(ages), 8)

    def test_whatever_happens_no_stiff_servo_is_called_limp(self):
        """Random hours of offs that get lost, servos that refuse, other programs behind SW1, 12 V that go: every whole reading
        is held against the registers of that moment."""
        limp = stiff = found = 0
        for seed in range(6):
            rng, r = random.Random(seed), self.limp(trace=False)
            for _ in range(60):
                what = rng.choice(("on", "off", "off", "lossy", "other", "volts", "restart", "wait"))
                if what == "on":
                    r.do("CLEAR_LATCH", mask=0x7FF)
                    r.do("ENERGISE", max_cycles=6)
                elif what == "off":
                    r.do("TORQUE_OFF", mask=rng.choice((ALL, ALL, 0b000101)), reserved=0, max_cycles=6)
                elif what == "lossy":
                    for sid in rng.sample(range(1, 7), 2):
                        r.bus.drop_replies(sid, count=rng.randrange(1, 4), addr=40)
                    if rng.random() < 0.5:
                        r.bus.drop_instructions(count=1, instr=fs.SYNC_WRITE, addr=40)
                    r.do("TORQUE_OFF", mask=ALL, reserved=0, max_cycles=6)
                elif what == "other":
                    who = rng.sample(range(1, 7), rng.choice((1, 3, 6)))
                    self.switched_over(r, lambda who=who: [fs._hold(r.bus.servo(sid)) for sid in who])         # noqa: SLF001
                elif what == "volts":
                    self.twelve_volts_off(r)
                elif what == "restart":
                    r.sb.reset(3)
                    r.session()
                for _ in range(rng.randrange(3, 40)):
                    r.cycles(1)
                    state = r.last_state()
                    if state is None or state["missed_mask"] or state["board_us"] < r.now - 2 * S.TICK_US:
                        continue
                    truth = sum(bool(v) << j for j, v in enumerate(on(r.bus)))
                    self.assertEqual(truth & ~state["torque_mask"], 0, (seed, what, on(r.bus), bin(state["torque_mask"])))
                    limp, stiff = limp + (not state["torque_mask"]), stiff + bool(state["torque_mask"])
                found += what == "other"
        self.assertGreater(limp, 1000)
        self.assertGreater(stiff, 1000)
        self.assertGreater(found, 20)


class TheFirstTorqueOn(LooksCase):
    """Where the joints stand is looked at in the torque-on's own read, once for an arm nobody has looked at."""

    def refused(self, r, sid=2):
        mark = r.mark()
        self.assertEqual((r.do("ENERGISE", max_cycles=6), r.last_ack["detail"]), ("band", 1 << sid - 1))
        r.run_us(500_000)
        self.assertEqual((r.writes(mark), on(r.bus)), ([], [0] * 6), "not one register was written")

    def test_a_joint_that_was_turned_past_its_end(self):
        r = self.limp()
        r.bus.place(2, PAST_ITS_END)
        r.run_us(50_000)
        self.refused(r)
        r.bus.place(2, HOME[1])                          # a hand turns it back
        r.run_us(50_000)
        self.assertEqual(r.do("ENERGISE", max_cycles=6), "ok", "nobody has to start anything anew")

    def test_the_band_is_the_starts_own(self):
        """``BOOT_POSITION_TOLERANCE_TICKS`` beyond each joint's window, both ends, and not a tick less; where the map itself ends
        the edge rule was there before."""
        reach, edge = spec.BOOT_POSITION_TOLERANCE_TICKS, spec.EDGE_REFUSE_MARGIN_TICKS
        r = self.limp()
        for j, (lo, hi) in enumerate(spec.WINDOWS):
            for tick, inside in ((lo - reach, True), (lo - reach - 1, False), (hi + reach, True), (hi + reach + 1, False)):
                if not edge <= tick <= 4095 - edge:
                    continue
                r.bus.place(j + 1, tick)
                r.run_us(30_000)
                with self.subTest(joint=j + 1, tick=tick):
                    self.assertEqual(r.do("ENERGISE", max_cycles=6), "ok" if inside else "band")
                r.sb.reset(3)                            # the next one is a start's first again
                r.bus.servo(j + 1).poke(40, 0)
                for servo in r.bus.servos:
                    servo.poke(40, 0)
                r.bus.place(j + 1, HOME[j])
                r.sb.reset(3)
                r.session()
                r.run_us(50_000)

    def test_after_the_students_own_off_nobody_refuses(self):
        r = self.energised(fs.v1_arm(present=HOME, gravity=False))
        self.assertEqual(r.do("TORQUE_OFF", mask=ALL, reserved=0), "ok")
        r.bus.place(2, 1500)                             # 548 ticks beyond its window, by hand
        r.run_us(SECOND)
        self.assertEqual(r.do("ENERGISE", max_cycles=6), "ok")

    def test_nor_when_the_stop_key_is_pressed_meanwhile(self):
        r = self.energised(fs.v1_arm(present=HOME, gravity=False))
        self.assertEqual(r.do("TORQUE_OFF", mask=ALL, reserved=0), "ok")
        r.sb.io0_low = True
        r.run_us(100_000)
        r.sb.io0_low = False
        r.bus.place(2, 1500)
        r.run_us(100_000)
        self.assertEqual(r.do("ENERGISE", max_cycles=6), "ok")

    def test_nor_after_the_off_of_an_arm_that_was_found_stiff(self):
        r = self.rig(fs.v1_arm(present=HOME, torque=True, gravity=False))
        r.session()
        r.run_us(50_000)
        self.assertEqual(r.do("TORQUE_OFF", mask=ALL, reserved=0), "ok")
        r.bus.place(2, 1500)
        r.run_us(50_000)
        self.assertEqual(r.do("ENERGISE", max_cycles=6), "ok")

    def test_nor_after_a_servo_that_lost_its_power_got_it_back(self):
        """One servo's 12 V plug, „aktivieren“, a lesson, „off“: the look owed since the plug is not made up for in the hand."""
        r = self.energised(fs.v1_arm(present=HOME, gravity=False))
        r.bus.brown_out([4])
        r.run_us(200_000)
        self.assertEqual(r.state, "mixed_torque")
        self.assertEqual(r.do("ENERGISE", max_cycles=6), "ok")
        self.assertEqual(r.do("TORQUE_OFF", mask=ALL, reserved=0), "ok")
        mark = len(r.bus.packets)
        r.bus.place(2, 1500)
        r.run_us(500_000)
        self.assertFalse([p for p in r.bus.packets[mark:] if p.instr == fs.PING], "nobody probes an arm in the hand")
        self.assertEqual(r.do("ENERGISE", max_cycles=6), "ok")

    def test_nor_when_the_arm_was_silent_while_it_held(self):
        """It kept its power, so nothing about it is unknown: no probe and no look when the student lets it go later."""
        r = self.energised(fs.v1_arm(present=HOME, gravity=False))
        for sid in range(1, 7):
            r.bus.set_silent(sid, True)
        r.run_us(2 * SECOND)
        for sid in range(1, 7):
            r.bus.set_silent(sid, False)
        r.run_us(200_000)
        self.assertEqual((r.state, codes(r)[-2:]), ("hold", ["bus_fault_latched", "bus_ok"]))
        self.assertEqual(r.do("TORQUE_OFF", mask=ALL, reserved=0), "ok")
        mark = len(r.bus.packets)
        r.bus.place(2, 1500)
        r.run_us(500_000)
        self.assertFalse([p for p in r.bus.packets[mark:] if p.instr == fs.PING])
        self.assertEqual(r.do("ENERGISE", max_cycles=6), "ok")

    def test_one_servo_without_its_power(self):
        """Its 12 V went, or it never took the torque: a hand can turn that joint, so the torque-on that brings it back looks."""
        for what in ("a brown-out", "an enable it did not take"):
            r = self.limp()
            if what == "a brown-out":
                self.assertEqual(r.do("ENERGISE", max_cycles=6), "ok")
                r.bus.brown_out([2])
            else:
                r.bus.ignore_writes(2, 40)
                self.assertEqual(r.do("ENERGISE", max_cycles=6), "ok")
            r.run_us(200_000)
            with self.subTest(what=what):
                self.assertEqual((r.state, on(r.bus)), ("mixed_torque", [1, 0, 1, 1, 1, 1]))
                r.bus.place(2, PAST_ITS_END)
                r.run_us(50_000)
                self.assertEqual((r.do("ENERGISE", max_cycles=6), r.last_ack["detail"]), ("band", 0b10))
                self.assertEqual(on(r.bus), [1, 0, 1, 1, 1, 1], "the others hold on")
                r.bus.place(2, HOME[1])
                r.run_us(50_000)
                self.assertEqual((r.do("ENERGISE", max_cycles=6), r.state), ("ok", "hold"))

    def test_every_way_the_arm_loses_its_power_by_itself(self):
        def restart(r):
            self.assertEqual(r.do("TORQUE_OFF", mask=ALL, reserved=0), "ok")
            r.sb.reset(3)
            r.session()

        def left_alone(r):
            r.heartbeat(None)
            r.run_us(spec.T_IDLE_TORQUE_OFF_US + SECOND)
            r.heartbeat(50_000)

        def silent_in_the_hand(r):
            self.assertEqual(r.do("TORQUE_OFF", mask=ALL, reserved=0), "ok")
            r.bus.set_silent(5, True)
            r.run_us(1_200_000)
            r.bus.set_silent(5, False)

        def dropped_by_the_board(r):
            r.bus.add_rule(SilentBehindTheEnable(4))
            self.assertEqual(r.do("ENERGISE", max_cycles=6), "read_after_energise")
        for what, loses in (("a restart", restart), ("five minutes alone", left_alone), ("the 12 V", self.twelve_volts_off),
                            ("a silent servo", silent_in_the_hand), ("the board's own abort", dropped_by_the_board)):
            r = self.energised(fs.v1_arm(present=HOME, gravity=False), trace=what != "five minutes alone")
            loses(r)
            r.run_us(1_500_000)
            with self.subTest(lost_by=what):
                self.assertEqual(on(r.bus), [0] * 6)
                r.bus.place(2, 1500)
                r.run_us(50_000)
                self.refused(r)


class WhichServosTheyAre(LooksCase):
    """The start's probe again, for a limp arm that was out of the board's hands."""

    @staticmethod
    def swap(r, sid=4, from_the_shop=True):
        """A servo as the shop sends it, or one set up for joint 1, with the number of the one that was there."""
        model = r.bus.servo(sid).model
        new = fs.factory_servo(sid, model, raw=2048.0) if from_the_shop else fs.provisioned_servo(sid, 0, present=2048, model=model)
        r.bus.servos[[s.id for s in r.bus.servos].index(sid)] = new
        new.planner = r.bus.planner
        new.set_inner_loop(r.bus.inner, heavy=False)

    def test_a_servo_that_was_swapped_gets_no_power(self):
        for limp, from_the_shop in ((True, True), (True, False), (False, False)):
            r = self.limp()
            if not limp:
                self.assertEqual(r.do("ENERGISE", max_cycles=6), "ok")
            old = r.bus.servo(4)
            self.twelve_volts_off(r, 5, meanwhile=lambda r=r: self.swap(r, from_the_shop=from_the_shop))
            r.run_us(1_500_000)
            mark = r.mark()
            with self.subTest(limp_before=limp, from_the_shop=from_the_shop):
                self.assertEqual(r.state, "provision_fault")
                self.assertFalse(r.last_state()["flags"] & 1 << 4, "probe_ok")
                self.assertEqual(r.do("ENERGISE", max_cycles=6), "provision_fault")
                self.assertEqual((r.writes(mark), on(r.bus)), ([], [0] * 6))

                def its_own(r=r, old=old):
                    r.bus.servos[3] = old
                self.twelve_volts_off(r, 3, meanwhile=its_own)
                r.run_us(1_500_000)
                self.assertEqual(r.do("ENERGISE", max_cycles=6), "ok", "and its own again is fine")

    def test_what_it_costs_and_when(self):
        """As at a start: a look a second, beside a limp arm that has been silent for one, until all are there. None for a
        shorter silence, none for an arm that kept its power."""
        def pings(r, mark):
            return sum(p.instr == fs.PING for p in r.bus.packets[mark:])
        for what, holds, silent_s, looks in (("limp, 3 s", False, 3, True), ("limp, 0.5 s", False, 0.5, False), ("held, 3 s", True, 3, False)):
            r = self.limp()
            if holds:
                self.assertEqual(r.do("ENERGISE", max_cycles=6), "ok")
            mark = len(r.bus.packets)
            for sid in range(1, 7):
                r.bus.set_silent(sid, True)
            r.run_us(int(silent_s * SECOND))
            for sid in range(1, 7):
                r.bus.set_silent(sid, False)
            since, back = len(r.states()), r.now
            r.run_us(3 * SECOND)
            states = r.states()[since:]
            longest = max(b["board_us"] - a["board_us"] for a, b in zip(states, states[1:]))
            well = next(f["board_us"] for f in states if not f["missed_mask"] and f["kernel_state"] in (S.STATE["limp"], S.STATE["hold"]))
            with self.subTest(what=what):
                self.assertEqual(r.state, "hold" if holds else "limp")
                self.assertEqual(bool(pings(r, mark)), looks)
                self.assertLess(longest, 160_000 if looks else 15_000)
                self.assertLess(well - back, 1_300_000 if looks else 30_000)
                done = len(r.bus.packets)
                r.run_us(3 * SECOND)
                self.assertEqual(pings(r, done), 0, "and then no more")

    def test_a_torque_on_before_the_look(self):
        """The servos answer again and nobody has looked yet: „prüft gerade noch die Servos“, for a second at most. And a held
        arm with a servo that is fresh from the shop, whose answers come too late for a cycle: no servo gets power."""
        r = self.limp()
        self.twelve_volts_off(r, 3, meanwhile=lambda: self.swap(r))
        self.assertEqual(r.do("ENERGISE", max_cycles=40), "not_probed")
        r.run_us(1_200_000)
        self.assertEqual(r.do("ENERGISE", max_cycles=40), "provision_fault")
        r = self.energised(fs.v1_arm(present=HOME, gravity=False))
        self.twelve_volts_off(r, 3, meanwhile=lambda: self.swap(r))
        r.run_us(1_500_000)
        self.assertEqual(r.do("ENERGISE", max_cycles=40), "read")
        self.assertEqual(on(r.bus), [0] * 6)

    def test_a_motion_after_all_of_it(self):
        r = self.limp()
        self.twelve_volts_off(r)
        r.run_us(500_000)
        self.assertEqual(r.do("ENERGISE", max_cycles=6), "ok")
        self.assertEqual(r.do("CLEAR_LATCH", mask=0x7FF), "ok")
        self.assertEqual(r.traj(tick_path(HOME, [HOME[0] + 200, *HOME[1:]], 400_000)), "ok")
        r.run_us(600_000)
        self.assertIn("traj_done", codes(r))


if __name__ == "__main__":
    unittest.main()
