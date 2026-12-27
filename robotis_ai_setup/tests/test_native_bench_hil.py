# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Bench HIL, the checklist, against the soft board and an operator (``native_bench_hat.py``)."""

from __future__ import annotations

import math
import os
import sys
import unittest
from unittest import mock
from xml.etree import ElementTree

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from native_bench_hat import BenchCase, CablePort, PUT, REPO, S, SimClock, in_the_reading_too, patient, swapped  # noqa: E402

from native_bench_rig import NoBus, Rig  # noqa: E402

import b5_stall_smoothness as b5  # noqa: E402
import hil_checklist as hil  # noqa: E402
from edubotics_devboard import feetech_sim as fs  # noqa: E402
from edubotics_devboard import softflash as F  # noqa: E402
from edubotics_devboard.rig import HOME  # noqa: E402
from lib import hat_arm  # noqa: E402


# ── the little of 3-D arithmetic the directions need ─────────────────────────
URDF = os.path.join(REPO, "physical_ai_tools", "physical_ai_manager", "public", "v1-urdf", "v1.urdf")


def add(a, b):
    return [x + y for x, y in zip(a, b)]


def apply(m, v):
    return [sum(m[i][k] * v[k] for k in range(3)) for i in range(3)]


def times(a, b):
    return [[sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)] for i in range(3)]


def about(axis, angle):
    x, y, z = axis
    c, s = math.cos(angle), math.sin(angle)
    d = 1 - c
    return [[c + x * x * d, x * y * d - z * s, x * z * d + y * s], [y * x * d + z * s, c + y * y * d, y * z * d - x * s],
            [z * x * d - y * s, z * y * d + x * s, c + z * z * d]]


def from_rpy(rpy):
    return times(times(about((0, 0, 1), rpy[2]), about((0, 1, 0), rpy[1])), about((1, 0, 0), rpy[0]))


class Hil(BenchCase):
    LIMP = ("boot-is-limp", "no-probe-ack", "probe-while-booting", "diag-unsigned", "spare-servo")
    STANDING = tuple(hil.ITEMS)[tuple(hil.ITEMS).index("one-joint-at-a-time"):tuple(hil.ITEMS).index("idle-torque-off")]

    def run_hil(self, rig, items):
        verdict, doc, said = self.bench(hil, rig.sb, self.args(items=list(items), servo_port="sim"), port=rig.port,
                                        answer=rig.hand, servo_bus=rig.servo_bus)
        self.assertNotEqual(verdict, "stopped", doc)
        return verdict, doc["summary"], said

    def check(self, rig, items):
        verdict, summary, _said = self.run_hil(rig, items)
        self.assertEqual(summary["failures"], [])
        self.assertEqual(verdict, "no_bar", "not every item ran: no pass")
        self.assertEqual(summary.get("held_up"), None, "this computer was quiet")
        for item in items:
            self.assertNotIn(item, summary["not_run"], summary["not_run"].get(item))
        return summary["cases"]

    def test_the_board_as_it_is_with_the_arm_limp(self):
        self.check(Rig(self), self.LIMP)

    def test_a_limp_arm_between_two_motions_is_no_silence(self):
        """The heartbeats beside a limp arm carry no mark, and the time until the next one is nobody's silence: each item is run once."""
        self.check(Rig(self), ["brown-out", "reset-in-motion", "limp-claw"])

    def test_a_spare_servo_without_its_number_proves_nothing(self):
        """As the shop sends it, it is number 1: the board only misses a claw, and says nothing about its registers."""
        rig = Rig(self)
        rig.wrong = fs.factory_servo(1, raw=2635)
        rig.power = lambda on, ids=None: [(s.power_on() if on else None, rig.bus.set_silent(s.id, not on)) for s in rig.bus.servos]
        verdict, summary, _said = self.run_hil(rig, ["spare-servo"])
        self.assertEqual((verdict, summary["failures"]), ("no_bar", []))
        self.assertIn("no servo answered as number 6", summary["not_run"]["spare-servo"])
        self.assertFalse(any("THE TORQUE IS ASKED FOR" in q for q in self.asked), "nothing is asked of an arm without a claw")

    def test_a_slower_arm_is_a_sound_one_too(self):
        """The whole list on heavy joints whose position loop answers at 0.7 of the speed and whose motor has half the
        ramp: such an arm still settles where the nominal one stands."""
        bus = fs.v1_arm(present=HOME, heavy=True)
        for servo in bus.servos:
            servo.wn, servo.zeta, servo.am = servo.wn * 0.7, servo.zeta / 0.7, servo.am * 0.5
        cases = self.check(Rig(self, bus=bus), self.STANDING)
        self.assertGreater(cases["stops-in-teleop"]["hold-measured"]["settled_after_us"], 500_000)

    def test_an_arm_that_hangs(self):
        """2.4 times the tower guard's design passes: the guard counts on 2.6. One that hangs lower is a finding about the product: every stop
        stopped, and that is what is said, once."""
        import native_bench_arms as arms  # noqa: PLC0415
        items = ["torque-on-in-place", "stops-in-glide", "stops-in-teleop", "boot-key-replay"]
        cases = self.check(Rig(self, bus=arms.v1({"sag": 2.4}, present=HOME)), items)
        self.assertGreater(cases["stops-in-teleop"]["path-decel"]["rests_from_goal_ticks"], 35)
        _verdict, summary, said = self.run_hil(Rig(self, bus=arms.v1({"sag": 3.8}, present=HOME)), items)
        self.assertGreater(len(summary["failures"]), 10)
        self.assertEqual(sorted(summary["hangs"]), ["3", "4"])
        end = next(line for line in said if line.startswith("HIL: verdict by script fail"))
        self.assertIn("Only one thing failed, and it is not the board: the arm hangs low, joint 3 up to 6", end)
        self.assertEqual(end.count("hangs"), 1, end)
        self.assertIn("no program beside the tower", end)

    def test_the_board_as_it_is_with_the_arm_standing(self):
        cases = self.check(Rig(self), self.STANDING)
        self.assertGreater(cases["boot-key-glide"]["speed_ticks_s"], 100)
        self.assertLess(cases["cycle-time"]["max_cycle_us"], 5_000)
        self.assertEqual(cases["servo-cable"]["torque_mask"], 0x1F)

    EVERY_CYCLE = "    bp_exec_note(&k->exec, k->goal, k->board_us);\n"
    # item, one planted fault (file, its text, the replacement), the failure that must be named
    BROKEN = {
        "it comes back without its latch": ("reset-in-motion", "kernel.c", "    if (k->torque_mask) latch(k, L_RESTART_HOLD); /* FX-C3b */\n",
                                            "", "not restart_hold alone"),
        "it comes back to another goal": ("reset-in-motion", "kernel.c", EVERY_CYCLE,
                                          EVERY_CYCLE + "    if (k->cycle == 20u) k->held[0] += 60;\n", "ticks from the last one, or changed"),
        "it is deaf to the BOOT key": ("boot-key-glide", "kernel.c", "    if (low) {\n        k->key_high = 0;",
                                       "    if (low == 7) {\n        k->key_high = 0;", "did not notice: press the BOOT key"),
        "it is deaf to DTR": ("dtr-alone", "kernel.c", "    if (low) {\n        k->key_high = 0;",
                              "    if (low == 7) {\n        k->key_high = 0;", "did not notice DTR alone"),
        "the key latches and the path goes on": ("boot-key-replay", "kernel.c",
            "    if (moving_state(k->state)) path_decel(k);\n    else if (mode_state(k->state)) hold(k, HOLD_COMMANDED); /*",
            "    if (mode_state(k->state)) hold(k, HOLD_COMMANDED); /*", "did not reach its hold"),
        "the key does not end teleop": ("boot-key-teleop", "kernel.c",
            "    else if (mode_state(k->state)) hold(k, HOLD_COMMANDED); /* no TELEOP_LOST / SETPOINT_LOST on top */\n",
            "\n", "did not reach its hold"),
        "the latch clears under the finger": ("boot-key-setpoint", "kernel.c",
            "    if ((mask & L_STOP_KEY) && (k->latch & L_STOP_KEY) && k->key_down) return BP_CODE_STOP_KEY_HELD;\n", "",
            "CLEAR_LATCH was answered ok"),
        "it is slow to see a silent servo": ("servo-cable", "generated/bp_arm_spec.h", "#define BP_READ_FAIL_STOP_US 1000000",
                                             "#define BP_READ_FAIL_STOP_US 1300000", "latched after 1.3"),
        "it believes in the servo that lost its power": ("servo-cable", "kernel.c", "    if (torque == 0) {\n",
                                                         "    if (torque == 0) return;\n    if (torque == 77) {\n", "the servo lost its power, but"),
        "it takes the torque up again by itself": ("brown-out", "kernel.c", "        event(k, BP_CODE_BUS_OK, 0, 0, 0, 0, 0, 0);\n",
            "        event(k, BP_CODE_BUS_OK, 0, 0, 0, 0, 0, 0);\n        k->one_shot = 0;\n        k->torque_mask = 0x3F;\n"
            "        k->clear_bus_fault = 2;\n", "after the 12 V came back"),
        "it energises itself after a start": ("boot-is-limp", "kernel.c", EVERY_CYCLE,
                                              EVERY_CYCLE + "    if (k->cycle > 100u) k->torque_mask = 1;\n", "without a command"),
        "it needs longer than a cycle now and then": ("cycle-time", "kernel.c", EVERY_CYCLE,
            EVERY_CYCLE + "    if (k->cycle % 50u == 0u) {\n        bp_bus_reply_t r[N];\n        int n;\n"
            "        for (n = 0; n < 12; n++) bp_bus_sync_read(k->hal, BP_REG_PRESENT_POSITION, 6, k_ids, N, r);\n    }\n",
            "ran over their 10 ms"),
        "it answers STOP and goes on": ("stops-in-glide", "kernel.c",
            "static uint16_t cmd_stop(bp_kernel_t *k, const bp_stop_t *c)\n{\n",
            "static uint16_t cmd_stop(bp_kernel_t *k, const bp_stop_t *c)\n{\n"
            "    if (moving_state(k->state) || mode_state(k->state)) return BP_RESULT_OK;\n", "hold-commanded: the arm went on"),
        "it answers STOP in a stream and goes on": ("stops-in-setpoint", "kernel.c",
            "static uint16_t cmd_stop(bp_kernel_t *k, const bp_stop_t *c)\n{\n",
            "static uint16_t cmd_stop(bp_kernel_t *k, const bp_stop_t *c)\n{\n"
            "    if (moving_state(k->state) || mode_state(k->state)) return BP_RESULT_OK;\n", "path-decel: the arm went on"),
        "it answers MODE HOLD and goes on": ("stops-in-teleop", "kernel.c",
            "            hold(k, HOLD_COMMANDED); /* entry and exit change no goal */\n            return BP_RESULT_OK;\n",
            "            return BP_RESULT_OK;\n", "mode-hold: the arm began to stop 200"),
        "a stop command jumps to the hold": ("stops-in-replay", "kernel.c",
            "        if (c->kind == BP_STOP_KIND_PATH_DECEL) path_decel(k);\n",
            "        if (c->kind == BP_STOP_KIND_PATH_DECEL) hold(k, HOLD_COMMANDED);\n", "path-decel: the hold came after 0 ms"),
        "nobody watches TELEOP's rows": ("teleop-without-rows", "generated/bp_arm_spec.h", "#define BP_T_STREAM_US 1000000",
                                          "#define BP_T_STREAM_US 60000000", "no teleop_lost"),
        "rows count as heartbeats": ("rows-without-heartbeats", "kernel.c",
            "        if (d->frame_us > k->watch.stream_ref_us) k->watch.stream_ref_us = d->frame_us;\n",
            "        if (d->frame_us > k->watch.stream_ref_us) k->watch.stream_ref_us = d->frame_us;\n"
            "        if (d->frame_us > k->watch.last_hb_us) k->watch.last_hb_us = d->frame_us;\n", "no setpoint_lost"),
        "the torque comes on without the seed": ("torque-on-in-place", "kernel.c",
            "    bp_bus_sync_write(k->hal, BP_REG_ACCELERATION, 7, k_ids, blocks, N);\n    /* (6)",
            "    (void)blocks;\n    /* (6)", "joint 1 moved"),
        "the key needs a quarter of a second": ("dtr-alone", "generated/bp_arm_spec.h",
            "#define BP_STOP_KEY_DEBOUNCE_CYCLES 3", "#define BP_STOP_KEY_DEBOUNCE_CYCLES 28", "ms to see the line"),
        "joints 2 and 3 are mixed up in the write": ("one-joint-at-a-time", *swapped(1, 2)[0], "joint 3's reading moved"),
        "joint 1 runs the other way, and reads so": ("one-joint-at-a-time", "kernel.c", PUT,
            PUT.replace("(uint16_t)tick)", "(uint16_t)(j == 0u ? 4096 - tick : tick))"), "should have moved so: clockwise"),
        "joint 2 is written 2 degrees off": ("servos-asked-directly", "kernel.c", PUT,
            PUT.replace("(uint16_t)tick)", "(uint16_t)(tick + (j == 1u ? 23 : 0)))"), "servo 2 holds goal 2449, 2426 was"),
        "servo 4 gets a tenth of the speed": ("servos-asked-directly", "kernel.c", PUT,
            PUT.replace("(uint16_t)BP_GOAL_SPEED_CAP_STEPS)", "(uint16_t)(j == 3u ? 300 : BP_GOAL_SPEED_CAP_STEPS))"),
            "servo 4 holds goal_speed 300"),
        "no speed cap is written": ("servos-asked-directly", "kernel.c", PUT,
            PUT.replace("(uint16_t)BP_GOAL_SPEED_CAP_STEPS", "(uint16_t)0"), "servo 1 holds goal_speed 0"),
        "joint 3 is reported 30 ticks beside": ("servos-asked-directly", "kernel.c",
            "        k->pos[j] = decode_tick(&got->data[0]);\n",
            "        k->pos[j] = decode_tick(&got->data[0]) + (j == 2u ? 30 : 0);\n", "servo 3 stands at"),
        "its temperatures stand still": ("servos-asked-directly", "health.c",
            "        s->temp_c = r.data[1]; ", "        s->temp_c = 25; ", "servo 2 is at 38 °C, the board reads 25"),
        "a limp claw is given goals": ("limp-claw", "kernel.c", "    case S_MIXED:\n    case S_LIMP: return BP_CODE_TORQUE_OFF;\n"
                                       "    case S_HOLD:\n    case S_MOVING:\n",
                                       "    case S_LIMP: return BP_CODE_TORQUE_OFF;\n    case S_MIXED: return BP_RESULT_OK;\n"
                                       "    case S_HOLD:\n    case S_MOVING:\n", "TRAJ was answered ok"),
        "it takes any servo": ("spare-servo", "probe.c", "    } else if (!r->arm.ok) {\n", "    } else if (0) {\n",
                               "the probe says ok"),
    }

    def test_every_broken_board_fails_and_is_named(self):
        cores = self.broken_cores([[fault] for _item, *fault, _says in self.BROKEN.values()])
        for (name, (item, *_fault, says)), core in zip(self.BROKEN.items(), cores):
            with self.subTest(board=name):
                verdict, summary, _said = self.run_hil(Rig(self, core=core), [item])
                self.assertEqual(verdict, "fail")
                self.assertIn(says, " ".join(summary["failures"]))

    def test_two_joints_mixed_up_in_the_writing_and_the_reading_are_seen_by_the_operator_alone(self):
        core = self.broken_cores([in_the_reading_too(0, 4)])[0]
        with mock.patch.object(b5, "CASES", ("replay:0", "stream:0")):
            verdict, doc, _said = self.bench(b5, self.board(fs.v1_arm(present=HOME), core=core), self.args())
        self.assertEqual((verdict, doc["summary"]["failures"]), ("pass", []), "by the board's word all is well")
        verdict, summary, _said = self.run_hil(Rig(self, core=core), ["one-joint-at-a-time", "servos-asked-directly"])
        self.assertEqual(verdict, "fail")
        self.assertIn("the board moved joint 1, the operator saw 5 move", " ".join(summary["failures"]))
        self.assertIn("servo 1 holds goal", " ".join(summary["failures"]))

    def test_the_idle_torque_off(self):
        """300 s, played in 5: the constant shortened in the board and in the program alike."""
        def idle_of(board_s):
            return self.broken_cores([[("generated/bp_arm_spec.h", "#define BP_T_IDLE_TORQUE_OFF_US 300000000",
                                        f"#define BP_T_IDLE_TORQUE_OFF_US {int(board_s * 1e6)}")]])[0]

        with mock.patch.object(hil, "IDLE_US", 5_000_000):
            for board_s, says in ((5, None), (6.5, "went off after 6.5"), (60, "did not go off")):
                with self.subTest(board_s=board_s):
                    verdict, summary, _said = self.run_hil(Rig(self, core=idle_of(board_s)), ["idle-torque-off"])
                    if says is None:
                        self.assertEqual((verdict, summary["failures"]), ("no_bar", []))
                    else:
                        self.assertEqual(verdict, "fail")
                        self.assertIn(says, " ".join(summary["failures"]))

    def test_the_two_idle_items_one_after_the_other(self):
        """As the sitting runs them, in one session: the second must not take the first one's fall for its own."""
        shorter = ("generated/bp_arm_spec.h", "#define BP_T_IDLE_TORQUE_OFF_US 300000000", "#define BP_T_IDLE_TORQUE_OFF_US 9000000")
        with mock.patch.object(hil, "IDLE_US", 9_000_000), mock.patch.object(hil, "RESTART_S", 0.5):
            rig = Rig(self, core=self.broken_cores([[shorter]])[0])
            rig.reboots = True
            _verdict, summary, _said = self.run_hil(rig, ["idle-torque-off", "idle-across-restart"])
        self.assertEqual(summary["failures"], [])
        self.assertAlmostEqual(summary["cases"]["idle-across-restart"]["rtc_rate"], 1.0, delta=0.05)

    def test_a_reboot_with_another_message_in_the_same_write(self):
        """The stand-in for the package's REBOOT read a write as one message: with a second behind it, it met neither, and the item would have waited for a restart."""
        rig = Rig(self)
        rig.reboots = True
        arm = hat_arm.HatArm(rig.port, clock=SimClock(rig.sb), say=lambda _text: None)
        arm.connect()
        self.addCleanup(arm.disconnect)
        mark = arm.mark()
        self.assertEqual(arm.do("REBOOT", echo=True), "ok")
        arm.run(0.03)
        self.assertIsNotNone(arm.arrived(mark), "the other one reached the board")

    def test_the_idle_time_goes_on_across_a_restart(self):
        """The 300 s played in 9, on a board that has the REBOOT of the update package."""
        shorter = ("generated/bp_arm_spec.h", "#define BP_T_IDLE_TORQUE_OFF_US 300000000", "#define BP_T_IDLE_TORQUE_OFF_US 9000000")
        kept = "    return us > BP_T_IDLE_TORQUE_OFF_US ? BP_T_IDLE_TORQUE_OFF_US : (int64_t)us;\n"
        cases = {
            "as it is": ([], 0.0, None),
            "its oscillator 4 % fast": ([], 0.04, None),
            "its oscillator 4 % slow": ([], -0.04, None),
            "its oscillator 30 % fast": ([], 0.3, "fell EARLY, after 7."),
            "the count begins again": ([("watchdog.c", kept, "    (void)us;\n    return -1;\n")], 0.0, "the count began again"),
            "it falls at the restart": ([("watchdog.c", kept, "    us *= 100u;\n" + kept)], 0.0,
                                        "after the restart the arm no longer held"),
            "it falls a second early": ([("watchdog.c", kept, "    us += 1000000u;\n" + kept)], 0.0, "fell EARLY, after 8."),
        }
        with mock.patch.object(hil, "IDLE_US", 9_000_000), mock.patch.object(hil, "RESTART_S", 0.5):
            for name, (edits, off, says) in cases.items():
                with self.subTest(board=name):
                    rig = Rig(self, core=self.broken_cores([[shorter, *edits]])[0])
                    rig.reboots, rig.sb.rtc_off = True, off
                    verdict, summary, _said = self.run_hil(rig, ["idle-across-restart"])
                    if says is None:
                        self.assertEqual((verdict, summary["failures"]), ("no_bar", []))
                        self.assertAlmostEqual(summary["cases"]["idle-across-restart"]["rtc_rate"], 1 + off, delta=0.02)
                    else:
                        self.assertEqual(verdict, "fail")
                        self.assertIn(says, " ".join(summary["failures"]))
            rig = Rig(self, core=self.broken_cores([[shorter]])[0])
            verdict, summary, _said = self.run_hil(rig, ["idle-across-restart"])
            self.assertEqual((verdict, summary["failures"]), ("no_bar", []))
            self.assertIn("not needed yet: this firmware has no REBOOT", summary["not_run"]["idle-across-restart"])
            self.assertEqual(summary["not_in_firmware"], ["idle-across-restart"])
            self.assertLess(rig.clock.now_us, 8_000_000, "the board is asked before anybody waits for it")
            self.assertFalse(any("THE ARM" in q for q in self.asked[1:]), "and nothing moves for it")

    def test_a_standing_arm_is_restarted_after_his_answer(self):
        """The board refuses REBOOT (``busy``) while a command is under way. Under power every heartbeat carries one, and after a question one goes out at once."""
        update, authority = F.new_key(), F.new_key()
        image = F.make_image(1, variant=S.PROD, update_key=F.raw_public(update), authority_key=F.raw_public(authority), size=6_000)
        sb = self.board(flash=F.SoftFlash(image))
        arm = hat_arm.HatArm(lambda: S.SoftBoardSerial(sb), clock=SimClock(sb), say=lambda _text: None)
        self.addCleanup(arm.disconnect)
        arm.connect()
        arm.ready()
        items, starts = hil.Items(arm, patient(), None), {arm.hello["boot_id"]}
        for k in range(12):
            arm.clock.sleep(2.0 + k * 0.0008)                # he reads and answers; any moment of the board's cycle
            items.has_reboot()
            starts.add(arm.hello["boot_id"])
        self.assertEqual((len(starts), arm.state()["torque_mask"]), (13, hat_arm.ALL_SERVOS))

    def test_a_cycle_longer_than_3_ms_fails(self):
        for turnaround_us, says in ((100, None), (400, "a cycle took 5.0 ms, 3 is the most")):
            with self.subTest(turnaround_us=turnaround_us):
                rig = Rig(self)
                rig.bus.base_turnaround_us = turnaround_us
                verdict, summary, _said = self.run_hil(rig, ["cycle-time"])
                if says is None:
                    self.assertEqual((verdict, summary["failures"]), ("no_bar", []))
                    self.assertGreater(summary["cases"]["cycle-time"]["max_cycle_us"], 2_000)
                else:
                    self.assertIn(says, " ".join(summary["failures"]))

    def test_a_board_that_dies_when_spoken_to_while_it_starts_fails(self):
        rig = Rig(self)
        rig.fragile = True
        verdict, summary, _said = self.run_hil(rig, ["probe-while-booting"])
        self.assertEqual(verdict, "fail")
        self.assertIn("start 1: no answer", " ".join(summary["failures"]))

    def test_a_board_that_refuses_an_unsigned_image_fails(self):
        rig = Rig(self)
        rig.refuses_unsigned = True
        verdict, summary, _said = self.run_hil(rig, ["diag-unsigned"])
        self.assertEqual(verdict, "fail")
        self.assertIn("does not run", " ".join(summary["failures"]))

    def test_the_directions_the_operator_is_asked_for_are_the_arms(self):
        """The words of WAYS, from the URDF: at HOME the claw points along −x, up is +z."""
        root = ElementTree.parse(URDF).getroot()
        joints = {j.get("name"): ([float(v) for v in j.find("origin").get("xyz").split()],
                                  [float(v) for v in j.find("origin").get("rpy").split()],
                                  [float(v) for v in j.find("axis").get("xyz").split()])
                  for j in root.findall("joint") if j.find("axis") is not None}

        def claw_and_axes(q):
            place, turn, axes = [0.0, 0.0, 0.0], about((0, 0, 1), 0.0), []
            for name, angle in zip(("joint1", "joint2", "joint3", "joint4", "joint5"), q):
                xyz, rpy, axis = joints[name]
                place = add(place, apply(turn, xyz))
                turn = times(turn, from_rpy(rpy))
                axes.append(apply(turn, axis))
                turn = times(turn, about(axis, angle))
            return place, axes

        home = list(hat_arm.HOME[:5])
        at, axes = claw_and_axes(home)
        self.assertLess(at[0], -0.1, "the claw points along −x")
        for j in (1, 2, 3):
            turned = list(home)
            turned[j] += hil.WAYS[j][0] * hil.STEP_RAD
            rises = claw_and_axes(turned)[0][2] - at[2]
            self.assertGreater(abs(rises), 0.01)
            self.assertEqual(hil.WAYS[j][1], "the claw went up" if rises > 0 else "the claw went down")
        # a turn about an axis that points at the one who looks is counter-clockwise to him
        self.assertAlmostEqual(axes[0][2], -1.0, places=3)      # joint 1 points down, he looks from above
        self.assertEqual((hil.WAYS[0][0], hil.WAYS[0][1][:9]), (1, "clockwise"))
        self.assertAlmostEqual(axes[4][0], 1.0, places=3)       # joint 5 points back at the base, where he stands
        self.assertEqual((hil.WAYS[4][0], hil.WAYS[4][1][:7]), (1, "counter"))
        self.assertEqual((hil.WAYS[5][0], hil.WAYS[5][1]), (-1, "the claw closed a little"))   # 0 is closed

    def test_an_operator_who_does_not_look_is_noticed(self):
        rig = Rig(self)
        rig.lazy_eyes = {"Which joint": "1", "Which way": "a"}
        verdict, summary, _said = self.run_hil(rig, ["one-joint-at-a-time"])
        self.assertEqual(verdict, "fail")

    def test_without_the_servo_socket_the_list_does_not_pass(self):
        rig = Rig(self)
        rig.sw1 = lambda _to: None                       # the operator forgot the switch
        _verdict, summary, _said = self.run_hil(rig, ["servos-asked-directly"])
        self.assertIn("no servo answered at the servo socket", summary["not_run"]["servos-asked-directly"])
        rig = Rig(self)
        verdict, doc, _said = self.bench(hil, rig.sb, self.args(items=["servos-asked-directly"], servo_port=None),
                                         port=rig.port, answer=rig.hand)
        self.assertIn("--servo-port", doc["summary"]["not_run"]["servos-asked-directly"])

    def torques(self, rig):
        return [rig.bus.torque(sid) for sid in range(1, 7)]

    def test_sw1_moves_only_beside_a_limp_arm(self):
        """An operator who takes ten minutes over the small switch, one who has to hold the arm, a port that does not open:
        nothing falls, and nobody is left with an arm the board can no longer let go of."""
        def no_port():
            raise OSError("could not open port 'COM6'")

        for name, change in (("ten minutes", {}), ("no such port", {"servo_bus": no_port})):
            with self.subTest(name):
                rig = Rig(self)
                hand, away = rig.hand, []

                def slow(prompt, rig=rig, hand=hand, away=away):
                    if "SW1" in prompt:
                        away.append(self.torques(rig))
                        hand(prompt)
                        rig.sb.advance(600_000_000)
                        away.append(self.torques(rig))
                        return ""
                    return hand(prompt)

                rig.hand = slow
                vars(rig).update(change)
                _verdict, summary, _said = self.run_hil(rig, ["servos-asked-directly", "limp-claw"])
                self.assertEqual(away, [[0] * 6] * 4)
                self.assertFalse(isinstance(rig.sb.bus, NoBus), "SW1 is back")
                self.assertEqual(summary["failures"], [])
                self.assertNotIn("limp-claw", summary["not_run"], "the list went on")
                self.assertEqual("could not open port" in summary["not_run"].get("servos-asked-directly", ""), bool(change))

    def test_an_arm_moved_while_sw1_was_away_is_no_failure(self):
        rig = Rig(self)
        hand = rig.hand

        def touches(prompt):
            if "SW1 back" in prompt:
                rig.bus.move_by(3, 6)
            return hand(prompt)

        rig.hand = touches
        _verdict, summary, _said = self.run_hil(rig, ["servos-asked-directly"])
        self.assertEqual(summary["failures"], [])
        self.assertIn("joint 3 was moved", summary["not_run"]["servos-asked-directly"])

    def test_an_answer_after_the_board_let_go_ends_the_item_and_not_the_record(self):
        """Each question while the arm is under power says what the board does without an answer; one that took longer is
        no failure of the board."""
        rig = Rig(self)
        hand = rig.hand

        def slow(prompt):
            if "the claw by hand" in prompt:
                rig.sb.advance(301_000_000)
            return hand(prompt)

        rig.hand = slow
        _verdict, summary, _said = self.run_hil(rig, ["limp-claw", "cycle-time"])
        self.assertEqual(summary["failures"], [])
        self.assertIn("took longer than the 5 minutes", summary["not_run"]["limp-claw"])
        self.assertNotIn("cycle-time", summary["not_run"], "the next item starts from the limp arm")
        under_power = [q for q in self.asked if q.startswith(hat_arm.UNDER_POWER)]
        self.assertTrue(any("claw by hand" in q for q in under_power))
        self.assertFalse(any("Lay it forward" in q for q in under_power), "that question is asked beside a limp arm")

    def test_a_port_that_fails_ends_the_list_and_not_the_record(self):
        cable = {"out": False, "pull_at": 10 ** 15}
        rig = Rig(self)

        def pull(prompt, hand=rig.hand):
            if "tap the RESET key" in prompt:
                cable["pull_at"] = rig.clock.now_us + 500_000
            return hand(prompt)

        rig.hand = pull
        verdict, doc, said = self.bench(hil, rig.sb, self.args(items=["limp-claw", "reset-in-motion", "cycle-time"], servo_port="sim"),
                                        port=lambda: CablePort(rig.sb, cable), answer=rig.hand, servo_bus=rig.servo_bus)
        self.assertEqual(verdict, "fail")
        summary = doc["summary"]
        self.assertEqual(summary["cases"]["limp-claw"]["failures"], [])
        self.assertIn("reset-in-motion: the device was removed", summary["failures"])
        self.assertEqual(summary["not_run"]["cycle-time"], "the session ended before it")
        self.assertIn(hat_arm.UNHEARD, said, "nobody can ask the servos any more, and it says so")

    def test_an_operator_who_did_nothing_is_no_failure_of_the_board(self):
        rig = Rig(self)
        rig.turns_the_base_by = 100
        verdict, summary, _said = self.run_hil(rig, ["torque-on-in-place"])
        self.assertEqual((verdict, summary["failures"]), ("no_bar", []))
        self.assertIn("100 ticks only", summary["not_run"]["torque-on-in-place"].replace("101", "100"))
        for item in ("reset-in-motion", "boot-key-replay", "servo-cable"):
            rig = Rig(self)
            rig.sleepy = True
            verdict, summary, _said = self.run_hil(rig, [item])
            with self.subTest(item=item):
                self.assertEqual((verdict, summary["failures"]), ("no_bar", []))
                self.assertIn("the operator did not", summary["not_run"][item])
        rig = Rig(self)
        rig.keep_down = False
        _verdict, summary, _said = self.run_hil(rig, ["boot-key-glide"])
        self.assertIn("let go too early", summary["not_run"]["boot-key-glide"])


if __name__ == "__main__":
    unittest.main()
