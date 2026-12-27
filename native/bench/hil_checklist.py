# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Bench HIL: what the board does when things go wrong at the arm, item by item (spec B, B09; appendix proofs §2 HIL).

The script says what to do with your hands and judges what the board did. On the ``prod`` image; the arm lies limp for
the first items and stands at HOME for the rest. ``--items`` runs some of them; the verdict is „pass“ only when
every item ran and passed. Three items wait for the firmware's update package (spec B, B10), and ``idle-across-restart`` for its
REBOOT, which the item asks the board for before anybody waits; until then the best verdict is „no_bar“ with those named.

No item takes the board's word alone. Two have another witness for what the board reads and writes:
``servos-asked-directly`` lets the arm go limp, switches the servo bus over to this computer and reads the servos' own
registers (only on a HAT whose SW1 is not glued yet), and in ``one-joint-at-a-time`` you say which joint moved and which
way. Elsewhere the board's clock is held against this computer's, and the arm must stand where the program sent it
(``lib/hat_bars.py``).

    python native/bench/hil_checklist.py --bench --port COM5 --servo-port COM6 --arm-serial V1-0001 \\
        --image-sha256 <app sha256>
"""

from __future__ import annotations

import argparse
import functools
import math
import operator
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import b4_link_loss as b4  # noqa: E402
from lib import announce, bench_bus, hat_arm, hat_bars, hat_link, keyboard  # noqa: E402
from lib.hat_arm import ALL_SERVOS, G, LATCH, STATE_NAME, TICK_US, BenchStop, NotDone, NotInFirmware, Uneven  # noqa: E402
from lib.hat_arm import code_name, convert, spec  # noqa: E402

BOOTS = 20
BOOT_ANSWERS_S = 2.0
OPERATOR_S = 30.0                    # how long the operator has for a plug or a switch
READ_FAIL_US = int(spec.READ_FAIL_STOP_S * 1e6)
IDLE_US = spec.T_IDLE_TORQUE_OFF_US
BAR_IDLE_US = 1_000_000
REBOOT_AT = 2 / 3                    # of the idle time
RESTART_S = 3.0                      # what a restart takes at most: 0.4 s under QEMU, unmeasured on the chip
# What the board's RTC says of the time before and in a restart: BP_IDLE_RTC_PCT of it counts, and the board relies on its
# oscillator being no more than this much off (core/watchdog.h; nobody has measured it: this item does).
RTC_BELIEVED, RTC_OFF_MOST = 0.95, 0.05
# X9 with fast servos; the wire alone takes 2.0 to 2.6 ms (owner, D-20261223-bench-bars-cycle-and-stream).
BAR_CYCLE_US = 3_000
GLIDE = b4.GLIDE_TARGET
KEY_MOTIONS = ("glide", "replay", "teleop", "setpoint")
ON_A_PATH = ("glide", "replay", "dtr")  # these brake along their path; a stream keeps its last goal
STOP_AT_S = 1.6                      # into the motion: both paths are near their fastest
STOP_KINDS = {"path-decel": G.STOP_KIND_PATH_DECEL, "hold-commanded": G.STOP_KIND_HOLD_COMMANDED,
              "hold-measured": G.STOP_KIND_HOLD_MEASURED, "mode-hold": None}
COMMAND_BAR_US = 2 * TICK_US         # from a command's arrival to the stop, by the board's clock: the cycle it falls into, and the one that shows it
ANSWER_S = 0.05                      # there and back for a question the board's link answers at once. By this computer's clock, which may only take longer
DTR_BAR_US = 60_000                  # three readings of the key, a cycle, and 20 ms for the line to reach the pin over USB
# One joint at a time: the step, which way it goes, and the other way (test_native_bench_hil.py derives the words from
# the arm's URDF). The arm stands at HOME, its claw forward.
STEP_RAD = math.radians(10)
MOVED_WITHIN_TICKS = 24              # of the 114 of the step: twice what a resting joint may be off (hat_bars.REST_TICKS)
WAYS = (
    (+1, "clockwise, seen from above", "counter-clockwise, seen from above"),
    (-1, "the claw went up", "the claw went down"),
    (-1, "the claw went down", "the claw went up"),
    (+1, "the claw went up", "the claw went down"),
    (+1, "counter-clockwise, seen from the base towards the claw", "clockwise, seen from the base towards the claw"),
    (-1, "the claw closed a little", "the claw opened a little"),
)
JOINT_WORDS = "1 the base, 2 the shoulder, 3 the elbow, 4 the wrist, 5 the roll of the claw, 6 the claw"
# Every joint somewhere else, so that two that are mixed up show.
WITNESS = tuple(h + d for h, d in zip(hat_arm.HOME, (0.10, -0.06, 0.14, -0.18, 0.22, -0.25)))
SAME_TICKS, SAME_TEMP_C, SAME_VOLTAGE_DV = 4, 2, 3   # two readings of a still servo, seconds apart
TURN_TICKS = 200                     # about 18 degrees: what the operator turns the limp base by, at least
# The BOOT and the RESET key sit on the HAT. In these motions the claw stays in front of the base; behind it only the elbow comes out.
BEHIND = "The key is on the HAT: reach it from BEHIND the base, your head away (in front the claw comes 32 cm out, behind the elbow 12)."
MOTION = {
    "glide": ("it turns on its base", [hat_arm.leg_path(hat_arm.HOME, GLIDE, 5.0)]),
    **{name: ("every joint swings", [hat_arm.replay_points()]) for name in ("replay", "teleop", "setpoint")},
}
STEPS = [hat_arm.leg_path(hat_arm.HOME, [h + sign * STEP_RAD * (k == j) for k, h in enumerate(hat_arm.HOME)], 1.0)
         for j, (sign, _way, _other) in enumerate(WAYS)]
# What moves in an item, and its paths; an item that is not named here has the arm limp, or standing at HOME.
MOVES = {
    "one-joint-at-a-time": ("one joint after the other turns by 10 degrees, each after a question", STEPS),
    "torque-on-in-place": ("it falls limp; you turn its base; the torque comes on again where it lies", []),
    "limp-claw": ("the claw goes limp, the rest holds; at the end its torque comes on again", []),
    "cycle-time": ("every joint swings for 24 seconds", MOTION["replay"][1]),
    "servos-asked-directly": ("it goes to a pose and falls limp from there", [hat_arm.leg_path(hat_arm.HOME, WITNESS, 2.0)]),
    **{f"stops-in-{m}": (f"{what}, four times, and is stopped each time", paths) for m, (what, paths) in MOTION.items()},
    "teleop-without-rows": ("every joint swings; the stream ends and it must stop by itself", MOTION["teleop"][1]),
    "rows-without-heartbeats": ("every joint swings; the heartbeats end and it must stop by itself", MOTION["setpoint"][1]),
    "reset-in-motion": ("it turns on its base while you tap the RESET key", MOTION["glide"][1]),
    **{f"boot-key-{m}": (f"{what} until you press the BOOT key", paths) for m, (what, paths) in MOTION.items()},
    "dtr-alone": ("it turns on its base and is stopped", MOTION["glide"][1]),
    "servo-cable": ("it stands at HOME; you pull the claw's cable", []),
    "brown-out": ("it falls when you switch the 12 V off", []),
    "idle-torque-off": ("it stands at HOME for five minutes and then falls limp by itself", []),
    "idle-across-restart": ("it stands at HOME for five minutes and then falls limp by itself", []),
}
LATER = {
    "dfu-signature": "an update that is unsigned or signed by a foreign key is refused dfu_signature",
    "passthrough-idle": "unlocked, 5 s without a word, still unlocked: the monitor does not fire",
    "prov-nonces": "1 000 challenges over 20 reboots without a repeated nonce",
}


def judge_cycles(health):
    """X9 on HEALTH messages, each a tenth of a second: ``({numbers}, [failures])``."""
    whole = [h["max_cycle_us"] for h in health if not h["bus_missed"] and not h["bus_corrupt"]]
    out = {"max_cycle_us": max(whole, default=None), "with_lost_replies_us": max((h["max_cycle_us"] for h in health), default=None),
           "healths": len(health), "healths_without_a_lost_reply": len(whole)}
    out.update({key: sum(h[key] for h in health) for key in ("cycle_overruns", "bus_missed", "bus_corrupt")})
    failures = [hat_arm.Certain(f"{out['cycle_overruns']} cycles ran over their 10 ms")] if out["cycle_overruns"] else []
    if not whole or len(whole) < len(health) // 2:
        failures.append(f"only {len(whole)} of {len(health)} tenths of a second without a lost reply")
    elif out["max_cycle_us"] > BAR_CYCLE_US:
        failures.append(f"a cycle took {out['max_cycle_us'] / 1000:.1f} ms, {BAR_CYCLE_US / 1000:.0f} is the most")
    return out, failures


class Items:
    """Each item: ``(numbers, [failures], raw rows)``; ``NotDone`` when the operator's part did not happen."""

    def __init__(self, arm, ask, opener, servo_bus=None, port="<this port>"):
        """``servo_bus()`` opens the HAT's servo socket as a ``BenchBus`` (None: no such port was named); ``port``: the board's."""
        self.arm, self.answer, self.opener, self.servo_bus, self.port = arm, ask, opener, servo_bus, port
        self.near = False                 # his hands may be at the arm: the next motion has a question of its own

    # ── helpers ────────────────────────────────────────────────────────────
    def ask(self, question):
        """A question that is not one before a motion."""
        self.near = True
        return self.answer(question)

    def go(self, question):
        """A question before a motion or before the torque comes on: only its word answers it."""
        keyboard.go(self.answer, question)
        self.near = False

    def limp(self):
        """The arm limp, as the operator left it (asked first when it still holds)."""
        self.arm.run(0.2)
        if self.arm.state()["torque_mask"]:
            self.release()
        self.arm.limp(self.answer)

    def release(self):
        self.near = True
        return self.arm.release(self.answer)

    def standing(self):
        """The arm at HOME, and this computer's clock laid beside the board's."""
        arm = self.arm
        arm.run(0.2)
        if arm.state()["torque_mask"] != ALL_SERVOS:
            arm.limp(self.answer)
            announce.by_hand(self.ask, "Lay the limp arm forward on the cushion as before a lesson.", announce.FIRST_GLIDE, "home")
            self.near = False
            arm.run(0.2)
            arm.ready()
        else:
            if self.near:
                self.go(announce.again("It glides back to HOME in 3 s, and then does what the line above says.", "home"))
            arm.clear_latches()
            arm.glide_home()
        arm.compare_clocks()              # afresh: two good clocks part by tens of ms in the hour this list takes

    def silent(self, seconds):
        """No STATE any more within ``seconds``: the board restarted or lost its power."""
        arm = self.arm
        end = arm.clock.now() + seconds
        while arm.clock.now() < end:
            mark = arm.mark()
            arm.run(0.3)
            if not arm.named("STATE", mark):
                return True
        return False

    def move(self, motion):
        """Starts one of the four motions; what stops it is judged from the board's memory."""
        arm = self.arm
        if motion in ("glide", "dtr"):
            arm.start(arm.leg(GLIDE, 5.0))
        elif motion == "replay":
            arm.start(hat_arm.replay_points())
        else:
            arm.must("MODE", mode=G.MODE_TELEOP if motion == "teleop" else G.MODE_SETPOINT, reserved=0)
            arm.rows = hat_arm.stream_rows(hat_arm.REPLAY_S, arm.clock.now(), teleop=motion == "teleop")

    def judged_stop(self, part, latch, word=None):
        """The stop of a motion by ``latch``; ``word``: the board's time of the cycle that took the last word, if it is a silence."""
        self.arm.run(b4.STOP_JUDGED_S)
        items = hat_arm.newest_motion(self.arm.ring())
        speeds = b4.speeds_of("glide" if part == "dtr" else part)
        numbers, failures = b4.judge_stop(items, word, speeds, self.arm.bars, latch, "brake" if part in ON_A_PATH else "hold")
        return numbers, failures, hat_arm.state_rows(part, items, self.arm)

    def says(self, question, wrong):
        """The operator's own eyes and hands, asked for a yes: ``[wrong]`` for a no."""
        return [] if keyboard.yes(self.ask, f"{question} (y/n) ") else [self.arm.sure(wrong)]

    def refused(self, name, expected, **fields):
        answer = self.arm.do(name, **fields)
        return [] if answer == expected else [f"{name} was answered {answer}, not {expected}"]

    def nothing_came(self, asked):
        """The board showed nothing of what the operator was to do: his answer tells a missed press from a deaf board. It still stands in the motion's mode, and
        the next item would be refused."""
        self.arm.do("MODE", mode=G.MODE_HOLD, reserved=0)
        if keyboard.yes(self.ask, f"The board noticed nothing. Did you {asked}? (y/n) "):
            return {}, [f"the board did not notice: {asked}"], []
        raise NotDone(f"the operator did not {asked}")

    def standstill(self):
        """A command that would move nothing if it were taken."""
        return convert.traj_frames([(0, self.arm.state()["goal"])])[0]

    # ── the board alone, the arm limp ──────────────────────────────────────
    def boot_is_limp(self):
        """The board never energises the arm by itself."""
        self.limp()
        self.ask("Switch the 12 V off and on again, then press the RESET key once and Enter ")
        self.arm.disconnect()
        ack = self.arm.connect()
        mark = self.arm.mark()
        self.arm.run(5.0)
        torqued = [f["torque_mask"] for f in self.arm.named("STATE", mark) if f["torque_mask"]]
        failures = ["a servo was torqued without a command"] if torqued or ack["torque_mask"] else []
        failures += self.says("Take the arm in your hand: is every joint soft?", "a joint is stiff on a board that says limp")
        return {"kernel_state": STATE_NAME.get(ack["kernel_state"]), "states": len(self.arm.named("STATE", mark))}, \
            failures, []

    def no_probe_ack(self):
        """A board that runs no firmware answers nothing, and one EN pulse brings it back."""
        self.limp()
        arm = self.arm
        arm.disconnect()
        self.ask("Hold the BOOT key, tap RESET, then let BOOT go; press Enter ")
        port = self.opener()
        try:
            link = hat_link.HatLink(port, clock=arm.clock.now)
            answered = link.probe(attempts=5, spread=1.0) is not None
            hat_link.en_pulse(port)
        finally:
            port.close()
        arm.connect()
        if answered:
            raise NotDone("the board still answered: BOOT was not held while RESET was tapped")
        return {"answered_in_download_mode": False}, [], []

    def probe_while_booting(self):
        """A host that talks all through the board's start: under QEMU this crashed the image (its interrupt matrix),
        on the chip it must not."""
        self.limp()
        arm = self.arm
        ids, slowest, failures = {arm.hello["boot_id"]}, 0.0, []
        for k in range(BOOTS):
            arm.beating = False
            hat_link.en_pulse(arm.ser)
            begin = arm.clock.now()
            answer = None
            while answer is None and arm.clock.now() - begin < BOOT_ANSWERS_S:
                arm.link.send("PROBE")
                answer = arm.link.wait(lambda n, _f: n == "PROBE_ACK", 0.005)
            if answer is None:
                failures.append(f"start {k + 1}: no answer within {BOOT_ANSWERS_S} s")
                break
            slowest = max(slowest, answer[2] - begin)
            ids.add(arm.link.hello()["boot_id"])
        if failures:                          # once more, with nobody talking
            hat_link.en_pulse(arm.ser)
            arm.clock.sleep(BOOT_ANSWERS_S)
        arm.connect()
        if not failures and len(ids) != BOOTS + 1:
            failures.append(f"{BOOTS} starts gave {len(ids) - 1} new boot_ids")
        return {"starts": BOOTS, "slowest_answer_s": round(slowest, 3), "boot_ids": len(ids)}, failures, []

    def diag_unsigned(self):
        """An unsigned image flashed over USB boots (owner R2); the signature guards updates, not the cable."""
        self.limp()
        arm = self.arm
        arm.disconnect()
        self.ask(f"In a SECOND window: python native/bench/flash_image.py diag --port {self.port} ; when it says that diag runs on the board, "
                 "press Enter here ")
        try:
            variant = arm.connect(within_s=15)["variant"]
        except BenchStop:
            variant = None
        arm.disconnect()
        self.ask(f"Now there: python native/bench/flash_image.py prod --port {self.port} ; when it says that prod runs, press Enter here ")
        back = arm.connect(within_s=15)["variant"]
        if back != G.VARIANT_PROD:
            raise BenchStop("the prod image is not back on the board")
        failures = [] if variant == G.VARIANT_DIAG else [f"the unsigned diag image does not run: variant {variant}"]
        return {"variant": variant}, failures, []

    def spare_servo(self):
        """A servo nobody provisioned, but for its number: the arm stays limp. One that has not even the number 6 is only missing, and
        a missing servo says nothing about the check of its registers."""
        self.limp()
        arm = self.arm
        self.ask("12 V off. Put the loose STS3215 with the number 6 in the claw's place (its cable into servo 5), 12 V on, press RESET, then Enter ")
        arm.disconnect()
        ack = arm.connect()
        code = code_name(ack["probe_code"])
        claw = code_name(ack["servos"][5]["fp_code"])
        failures = []
        if claw != "missing":
            self.go(REFUSED)
            failures = self.refused("ENERGISE", "provision_fault")
        if code == "ok":
            failures.append(f"the probe says {code}")
        if arm.state()["torque_mask"]:
            failures.append("a servo is torqued")
        self.ask("12 V off. Put the arm's own servo back, 12 V on, press RESET, then Enter ")
        arm.disconnect()
        if code_name(arm.connect()["probe_code"]) != "ok":
            raise BenchStop("the arm's own servos do not pass the probe any more")
        if claw == "missing":
            raise NotDone("no servo answered as number 6: give the loose servo its number first (the step „loose-3215-number“), and look at its cable")
        return {"probe": code, "servos": [code_name(s["fp_code"]) for s in ack["servos"]]}, failures, []

    # ── the arm at HOME ────────────────────────────────────────────────────
    def cycle_time(self):
        """X9: half a minute of motion, no bus cycle longer than 3 ms. A lost reply makes a cycle longer and is the bus's
        matter (B1): its tenth of a second is recorded, not judged. The path is sent before, so no command is in it."""
        self.standing()
        arm, health, points = self.arm, [], hat_arm.replay_points()
        for _ in range(3):
            start = arm.start(points, G.TRAJ_PURPOSE_REPLAY)
            mark = arm.mark()
            arm.finish(start, points[-1][1])
            health += arm.named("HEALTH", mark)[1:]    # the first one still counts the commands' cycles
        return *judge_cycles(health), []

    def one_joint_at_a_time(self):
        """Ten degrees, one joint after the other. The board's reading of THAT joint moves by them and no other's does;
        and the operator, who is not told which joint it was, says which one moved and which way: two joints mixed up in
        what the board writes AND reads show nowhere else."""
        self.standing()
        arm, out, failures = self.arm, {}, []
        for j, (sign, way, other) in enumerate(WAYS):
            arm.glide_home()
            before = arm.state()
            target = list(hat_arm.HOME)
            target[j] += sign * STEP_RAD
            self.go(announce.again("Look at it from where you stand: ONE joint turns by about 10 degrees.", "look"))
            arm.play(arm.leg(target, 1.0))
            arm.run(0.7)
            after = arm.state()
            step = after["goal"][j] - before["goal"][j]
            moved = [b - a for a, b in zip(before["pos"], after["pos"])]
            out[str(j + 1)] = {"step_ticks": step, "moved_ticks": moved}
            for k, ticks in enumerate(moved):
                if k == j and abs(ticks - step) > MOVED_WITHIN_TICKS:
                    failures.append(f"joint {j + 1} was sent {step} ticks and its reading moved {ticks}")
                if k != j and abs(ticks) > MOVED_WITHIN_TICKS:
                    failures.append(arm.sure(f"joint {j + 1} was sent and joint {k + 1}'s reading moved {ticks} ticks"))
            seen = keyboard.choose(self.ask, f"Which joint moved? {JOINT_WORDS}; 0 none, or more than one: ", tuple("0123456"))
            if seen != str(j + 1):
                said = f"the board moved joint {j + 1}, the operator saw {seen if seen != '0' else 'none, or more than one,'} move"
                failures.append(arm.sure(said) if seen != "0" else said)          # a joint that a stop cut short may have moved too little to be seen
                self.go(announce.again("The joint turns back.", "back"))
                continue
            words = sorted((way, other))
            told = keyboard.choose(self.answer, f"{announce.GOES_ON}Which way did it go? a) {words[0]}  b) {words[1]}: ", ("a", "b"))
            self.near = False
            if told != "ab"[words.index(way)]:
                failures.append(arm.sure(f"joint {j + 1} should have moved so: {way}; the operator says it did not"))
        return out, failures, []

    def servos_asked_directly(self):
        """The servos' own registers, read past the board: the goals, the speed cap and the acceleration the board WROTE, and
        the positions, temperatures and voltages it READS. The board brings the arm to a pose, holds it there and lets it go;
        only then does SW1 move. A servo keeps what was written to it when its torque goes off, and with SW1 away the board
        could not let go of an arm that holds."""
        if self.servo_bus is None:
            raise NotDone("name the HAT's servo socket with --servo-port")
        self.standing()
        arm = self.arm
        arm.play(arm.leg(WITNESS, 2.0))
        arm.run(1.0)
        stood = arm.state()
        if not self.release():
            raise BenchStop("the torque did not go off")
        arm.limp(self.answer)
        self.ask("Lay the limp arm down so that it rests by itself, and leave it and every cable alone until this item "
                 "is over. Move the slide switch SW1 on the HAT to the set-up position (servo bus to the servo socket), press "
                 "Enter ")
        lay = arm.state()["pos"]
        direct, no_port = {}, None
        try:
            bus = self.servo_bus()
            try:
                direct = {sid: (bus.dump(sid, 40, 10), bus.feedback(sid)) for sid in hat_arm.IDS}
            finally:
                bus.close()
        except OSError as exc:            # SW1 goes back first
            no_port = f"the servo socket's port failed: {exc}"
        mark = arm.mark()
        self.ask("Move SW1 back to the ESP32 position, press Enter ")
        if arm.event("bus_ok", OPERATOR_S, mark) is None and arm.state()["latch_mask"] & LATCH["bus_fault"]:
            raise BenchStop("the board does not see the servos again: is SW1 back in the ESP32 position?")
        if no_port:
            raise NotDone(no_port)
        mark = arm.mark()
        arm.run(1.0)
        told, health = arm.state(), arm.named("HEALTH", mark)[-1]["servos"]
        if not any(reading.ok for _registers, reading in direct.values()):
            raise NotDone("no servo answered at the servo socket: SW1 was not in the set-up position, or it is another port")
        wanted, out, failures = convert.command_ticks(WITNESS), {}, []
        for j, sid in enumerate(hat_arm.IDS):
            registers, reading = direct[sid]
            if not reading.ok or None in registers:
                failures.append(f"servo {sid} did not answer this computer")
                continue
            word = [registers[a - 40] | registers[a - 39] << 8 for a in (42, 44, 46, 48)]
            position = hat_bars.near(reading.position_raw, told["pos"][j])
            if abs(hat_bars.near(told["pos"][j], lay[j]) - lay[j]) > SAME_TICKS:
                raise NotDone(f"joint {j + 1} was moved while SW1 was away: leave the limp arm alone")
            row = {"torque_enable": registers[0], "acceleration": registers[1], "goal": word[0], "goal_time": word[1],
                   "goal_speed": word[2], "torque_limit": word[3], "position": reading.position_raw,
                   "temperature_c": reading.temperature_c, "voltage_dv": reading.voltage_dv}
            out[str(sid)] = dict(row, board={"goal": stood["goal"][j], "position": told["pos"][j],
                                             "temperature_c": health[j]["temp_c"], "voltage_dv": health[j]["voltage_dv"]})
            right = {"torque_enable": 0, "acceleration": spec.ACCELERATION_MOVING, "goal": wanted[j], "goal_time": 0,
                     "goal_speed": spec.GOAL_SPEED_CAP_STEPS, "torque_limit": spec.MAX_TORQUE_EXPECTED[j]}
            failures += [f"servo {sid} holds {name} {row[name]}, {value} was to be written" for name, value in right.items()
                         if row[name] != value]
            if stood["goal"][j] != wanted[j]:
                failures.append(f"the board says goal {stood['goal'][j]} for joint {j + 1}, {wanted[j]} was asked for")
            if abs(position - told["pos"][j]) > SAME_TICKS:
                failures.append(f"servo {sid} stands at {reading.position_raw}, the board reads {told['pos'][j]}")
            if abs(reading.temperature_c - health[j]["temp_c"]) > SAME_TEMP_C:
                failures.append(f"servo {sid} is at {reading.temperature_c} °C, the board reads {health[j]['temp_c']}")
            if abs(reading.voltage_dv - health[j]["voltage_dv"]) > SAME_VOLTAGE_DV:
                failures.append(f"servo {sid} has {reading.voltage_dv / 10} V, the board reads {health[j]['voltage_dv'] / 10}")
        return out, failures, []

    def torque_on_in_place(self):
        """A limp joint turned by hand is held where it stands: the servos still remember the goals of before, and the
        board writes the position over them before the torque comes on (the driver's seed)."""
        self.standing()
        arm = self.arm
        before = arm.state()["goal"][0]
        self.release()
        arm.limp(self.answer)
        self.ask("Turn the limp arm on its base (joint 1) by about 30 degrees to one side, leave it lying there, press Enter ")
        arm.run(0.3)
        lay = arm.state()["pos"]
        if abs(lay[0] - before) < TURN_TICKS:
            raise NotDone(f"the base was turned by {abs(lay[0] - before)} ticks only")
        self.go(announce.again("Its torque comes on where it lies. It should hold there and not move at all.", "on"))
        self.near = True                  # what he was told is this torque-on, and nothing after it
        mark = arm.mark()
        arm.energise()
        arm.run(2.0)
        states, moved, held = arm.named("STATE", mark), [], []
        for j, (lo, hi) in enumerate(spec.WINDOWS):
            # a joint that lay outside its window is pulled in to it, by the servo itself: that way is not judged
            held.append(max(lo, min(hi, lay[j])))
            reach = min(lay[j], held[j]), max(lay[j], held[j])
            moved.append(max(max(reach[0] - f["pos"][j], f["pos"][j] - reach[1], 0) for f in states))
        # friction held the limp joint where it lay; torqued, it sags as every held joint does
        failures = [f"joint {j + 1} moved {ticks} ticks at the torque-on"
                    for j, (ticks, bar) in enumerate(zip(moved, hat_bars.rest_bar(held, self.arm.bars))) if ticks > bar]
        return {"turned_by_ticks": lay[0] - before, "moved_ticks": moved}, failures, []

    def limp_claw(self):
        """P6: a servo that is off is never given a goal, and no motion runs without it."""
        self.standing()
        arm = self.arm
        failures = self.refused("TORQUE_OFF", "ok", mask=1 << 5, reserved=0)
        failures += self.refused("TRAJ", "torque_off", **self.standstill())
        failures += self.refused("MODE", "torque_off", mode=G.MODE_SETPOINT, reserved=0)
        arm.run(0.3)
        state = arm.state()
        if state["torque_mask"] != ALL_SERVOS & ~(1 << 5):
            failures.append(arm.sure(f"torque {state['torque_mask']:#x}: the other five should hold, the claw not"))
        failures += self.says("Open and close the claw by hand: is it soft, and does the rest of the arm stand firm?",
                              "the claw is not soft, or another joint is")
        self.go(announce.again("The claw's torque comes on again: it holds where it stands, and nothing else moves.", "on"))
        arm.energise()
        self.near = True
        return {"torque_mask": state["torque_mask"]}, failures, []

    def stops(self, motion):
        """The PC's own stop button, in all its forms, in a motion: STOP's three kinds and MODE HOLD. The arm stops at
        once, latches nothing, and rows that still come in do not move it."""
        self.standing()
        arm, out, failures, rows, slow = self.arm, {}, [], [], []
        for name, kind in STOP_KINDS.items():
            self.move(motion)
            arm.run(STOP_AT_S)
            mark = arm.mark()
            sent = arm.clock.now()
            answer = arm.do("MODE", mode=G.MODE_HOLD, reserved=0, echo=True) if kind is None else \
                arm.do("STOP", kind=kind, reserved=0, echo=True)
            command = arm.last_asked
            arm.run(1.0)
            arm.rows = []
            arm.run(b4.STOP_JUDGED_S - 1.0 + COMMAND_BAR_US / 1e6)
            items = hat_arm.newest_motion(arm.ring())
            style = "measured" if name == "hold-measured" else \
                "brake" if name == "path-decel" and motion in ON_A_PATH else "hold"
            going = ("moving",) if motion in ON_A_PATH else (motion,)
            at = next((i for i, f in enumerate(items) if STATE_NAME.get(f["kernel_state"]) not in going), None)
            found = [] if answer == "ok" else [f"answered {answer}"]
            if at is None or at < 2:
                numbers, more = {}, ["the arm went on" if items else "the board's memory does not hold the motion"]
            else:
                numbers, more = b4.judge_halt(items, at, style, b4.speeds_of(motion), self.arm.bars)
                taken, (came, back) = arm.taken(command, mark), arm.arrived(mark) or (None, None)
                numbers.update(after_command_us=None if taken is None else int(items[at]["board_us"] - taken),
                               after_arrival_us=None if came is None else int(items[at]["board_us"] - came))
                if taken is not None and numbers["after_command_us"] < 0:
                    more.append(f"the arm began to stop {-numbers['after_command_us'] / 1000:.0f} ms before the board had taken the command")
                if came is None:
                    slow += [] if answer is None else [f"{name}: the message that shows when it had arrived got lost"]
                elif numbers["after_arrival_us"] > COMMAND_BAR_US + TICK_US // 2:
                    more.append(arm.sure(f"the arm began to stop {numbers['after_arrival_us'] / 1000:.0f} ms after the command had arrived, {COMMAND_BAR_US / 1000:.0f} is the most"))
                elif back - sent > ANSWER_S:
                    slow.append(f"{name}: a question sent with it was answered after {(back - sent) * 1000:.0f} ms, {ANSWER_S * 1000:.0f} is the most")
                latched = functools.reduce(operator.or_, (f["latch_mask"] for f in items))
                if latched:
                    more.append("a stop that was asked for latched something")
            out[name] = numbers
            failures += [type(f)(f"{name}: {f}") for f in found + more]
            rows += hat_arm.state_rows(f"{motion}:{name}", items, arm)
            arm.do("MODE", mode=G.MODE_HOLD, reserved=0)      # also a board that did not stop is stopped before the next one
            arm.clear_latches()
            arm.glide_home()
        if slow and not failures:
            raise Uneven(f"{'; '.join(slow)}. Whether the way there was slow or the board's link cannot be told")
        return out, failures, rows

    def _silence(self, motion, latch, last_taken):
        """A stream, then one of its two signals ends (``last_taken``: the board's time of the cycle that took its last one) while the other
        goes on; its watchdog latches 1.0 s after that one arrived."""
        self.standing()
        arm = self.arm
        self.move(motion)
        arm.run(2.0)
        word = last_taken()
        arm.run(2.5)
        arm.rows, arm.beating = [], True
        return self.judged_stop(motion, latch, word)

    def teleop_without_rows(self):
        """The leader's relay falls silent and the heartbeats go on: TELEOP ends 1.0 s after the last row."""
        return self._silence("teleop", "teleop_lost", self.arm.last_row_taken)

    def rows_without_heartbeats(self):
        """The rows go on and the heartbeats stop: SETPOINT ends 1.0 s after the last heartbeat, whatever still arrives. When the arm stops is the question, not how it
        follows: without heartbeats there is no mark, and nobody can tell a lag from a computer that stood still."""
        numbers, failures, rows = self._silence("setpoint", "setpoint_lost", self.arm.last_heartbeat_taken)
        return numbers, [f for f in failures if not isinstance(f, hat_bars.OfARow)], rows

    def reset_in_motion(self):
        """The RESET key in a glide: the servos hold, the board comes back, adopts them and moves nothing."""
        self.standing()
        arm = self.arm
        boot_id = arm.hello["boot_id"]
        self.go(f"THE ARM MOVES. It turns on its base for 5 s; tap the RESET key while it does. {BEHIND} Type reset and Enter ")
        self.near = True
        self.move("glide")
        if not self.silent(5.5):
            return self.nothing_came("press the RESET key in the glide")
        before, last = arm.named("STATE")[-2:]
        a_cycle = b4.max_step(before["goal"], last["goal"])
        arm.connect()
        ack, mark = arm.hello, arm.mark()
        failures = []
        if ack["boot_id"] == boot_id:
            failures.append("the same boot_id: this was no restart")
        if ack["torque_mask"] != ALL_SERVOS or STATE_NAME.get(ack["kernel_state"]) != "hold":
            said = f"after the restart: state {STATE_NAME.get(ack['kernel_state'])}, torque {ack['torque_mask']:#x}"
            failures.append(arm.sure(said) if ack["torque_mask"] != ALL_SERVOS else said)
        arm.run(2.0)
        states = arm.named("STATE", mark)
        jump = b4.max_step(last["goal"], states[0]["goal"])
        moved = max(b4.max_step(states[len(states) // 2]["pos"], f["pos"]) for f in states[len(states) // 2:])
        if any(f["goal"] != states[0]["goal"] for f in states) or jump > 3 * a_cycle + 1:
            failures.append(f"the held goal is {jump} ticks from the last one, or changed")
        if moved > b4.BAR_HOLD_TICKS:
            failures.append(f"the arm moved {moved} ticks after the restart")
        if states[-1]["latch_mask"] != LATCH["restart_hold"]:
            failures.append(f"latches {hat_arm.latches(states[-1]['latch_mask'])}, not restart_hold alone")
        failures += self.refused("TRAJ", "latched", **self.standstill())
        return {"goal_jump_ticks": jump, "moved_ticks": moved, "new_boot_id": ack["boot_id"] != boot_id}, failures, \
            hat_arm.state_rows("reset", states, arm)

    def _key(self, motion, before, in_motion, let_go):
        """The BOOT key's level pulled low in a motion (by the operator told ``before``, or by ``in_motion``, which then
        says between which of the board's cycles) and high again by ``let_go``."""
        arm = self.arm
        self.standing()
        before()
        mark = arm.mark()
        self.move(motion)
        pressed = in_motion()
        event = arm.event("stop_key", hat_arm.REPLAY_S, mark)
        if event is None:
            if motion == "dtr":
                return {}, ["the board did not notice DTR alone"], []
            return self.nothing_came("press the BOOT key in the motion")
        numbers, failures, rows = self.judged_stop(motion, "stop_key")
        if pressed is not None:
            most, least = (int(event["board_us"] - us) for us in pressed)
            numbers.update(latched_after_us=most, latched_after_at_least_us=least)
            if most < 0:
                failures.append("the board said the key was down before the line was pulled")
            elif least > DTR_BAR_US:
                failures.append(f"the board took {least / 1000:.0f} ms to see the line, {DTR_BAR_US / 1000:.0f} is the most")
            elif most > DTR_BAR_US + 2 * TICK_US and not failures:
                raise Uneven(f"the line was pulled between {least / 1000:.0f} and {most / 1000:.0f} ms before the board saw it: this computer took too long "
                             "in between")
        if not arm.state()["flags"] >> G.STATE_FLAGS_BIT_STOP_KEY_DOWN & 1:
            raise NotDone("the key was let go too early: hold it until the script says so")
        failures += self.refused("CLEAR_LATCH", "stop_key_held", mask=LATCH["stop_key"])
        failures += self.refused("TRAJ", "latched", **self.standstill())
        let_go()
        arm.run(0.3)
        failures += self.refused("CLEAR_LATCH", "ok", mask=LATCH["stop_key"])
        presses = sum(name == "stop_key" for name, _f in arm.events(mark))
        if presses != 1:
            failures.append(f"{presses} stop_key events for one press")
        return numbers, failures, rows

    def boot_key(self, motion):
        """The BOOT key (S1) stops and holds the arm; while it is down nothing clears the stop."""
        return self._key(motion,
                         lambda: self.go(f"THE ARM MOVES: {MOTION[motion][0]}. Press the BOOT key while it does and KEEP IT DOWN until told. {BEHIND} "
                                         "Type press and Enter "),
                         lambda: None, lambda: self.ask("Let the BOOT key go, then press Enter "))

    def dtr_alone(self):
        """A foreign program that asserts DTR alone pulls IO0 low: a hold and a latch, never a motion."""
        ser = self.arm.ser

        def level(low):
            ser.dtr = low

        def assert_it():
            self.arm.run(2.0)
            before = self.arm.shown()
            level(True)
            return before, self.arm.shown()

        try:
            return self._key("dtr", lambda: None, assert_it, lambda: level(False))
        finally:
            level(False)

    def servo_cable(self):
        """A servo cable pulled at HOME: a second without its answers latches the bus fault; plugged back in, the
        fault heals by itself and the servo, which lost its power, is reported and not torqued."""
        self.standing()
        arm = self.arm
        mark = arm.mark()
        self.ask("Support the claw. After Enter pull the claw's cable (servo 6) out of servo 5 ")
        event = arm.event("bus_fault_latched", OPERATOR_S, mark)
        if event is None:
            return self.nothing_came("pull the claw's cable")
        states = arm.named("STATE", mark)
        latched = next(f for f in states if f["latch_mask"] & LATCH["bus_fault"])
        silent = [f for f in states if f["board_us"] <= latched["board_us"]]
        first = latched["board_us"]
        for f in reversed(silent):
            if not f["missed_mask"]:
                break
            first = f["board_us"]
        delay = latched["board_us"] - first
        failures = []
        if not 0 <= delay - READ_FAIL_US <= 2 * TICK_US:
            failures.append(f"the bus fault latched after {delay / 1e6:.3f} s of silence")
        self.ask("Plug the cable back in, then press Enter ")
        if arm.event("bus_ok", OPERATOR_S, mark) is None:
            return {"latch_after_us": delay}, failures + ["the bus fault did not heal"], []
        arm.run(3.0)
        state = arm.state()
        if state["latch_mask"] & LATCH["bus_fault"]:
            failures.append("the bus fault latch is still set")
        if not state["latch_mask"] & LATCH["servo_torque_lost"] or state["torque_mask"] & 1 << 5:
            failures.append(f"the servo lost its power, but the board says torque {state['torque_mask']:#x}, latches "
                            f"{hat_arm.latches(state['latch_mask'])}")
        if state["torque_mask"] != ALL_SERVOS & ~(1 << 5):
            failures.append(f"the other five should hold: torque {state['torque_mask']:#x}")
        return {"latch_after_us": delay, "torque_mask": state["torque_mask"]}, failures, []

    def brown_out(self):
        """The 12 V goes and comes back: nothing is energised again without a command."""
        self.standing()
        arm = self.arm
        self.ask("Support the arm with a hand under the forearm: it falls. Then switch the 12 V off, wait 3 s, switch it "
                 "on again, and press Enter ")
        arm.run(0.3)
        alive = not self.silent(0.3)      # the board itself may live on the USB cable or on the 12 V
        if not alive:
            arm.connect()
        mark = arm.mark()
        arm.run(5.0)
        states = arm.named("STATE", mark)
        torqued = max((f["torque_mask"] for f in states), default=None)
        failures = []
        if torqued is None:
            raise BenchStop("the board says nothing after the 12 V came back")
        if torqued:
            failures.append(f"torque {torqued:#x} after the 12 V came back")
        if alive and not states[-1]["latch_mask"] & LATCH["servo_torque_lost"]:
            failures.append(f"latches {hat_arm.latches(states[-1]['latch_mask'])}: the lost torque is not among them")
        failures += self.says("Take the arm in your hand: is every joint soft?", "a joint is stiff on a board that says limp")
        return {"board_survived": alive, "torque_mask": torqued,
                "latches": hat_arm.latches(states[-1]["latch_mask"])}, failures, []

    def idle_torque_off(self):
        """300 s without a heartbeat at HOME: the torque goes off, and a host that returns reads why (owner R5)."""
        self.standing()
        arm = self.arm
        self.go("THE ARM FALLS by itself 5 minutes after this answer, from HOME forward onto the cushion: clear its way, and keep a hand near the "
                "forearm at the end. (Ctrl+C: it falls after 5 minutes all the same.) Type wait and Enter ")
        arm.run(0.2)
        beat = arm.last_heartbeat_taken()
        mark = arm.mark()
        event = arm.event("idle_torque_off", (IDLE_US + 5 * BAR_IDLE_US) / 1e6, mark)
        if event is None:
            return {}, ["the torque did not go off"], []
        after = event["board_us"] - beat
        held = [f for f in arm.named("STATE", mark) if f["board_us"] < event["board_us"] - TICK_US]
        failures = []
        if abs(after - IDLE_US) > BAR_IDLE_US:
            failures.append(f"the torque went off after {after / 1e6:.2f} s")
        if any(f["torque_mask"] != ALL_SERVOS for f in held):
            failures.append("a servo let go before that")
        arm.disconnect()
        ack = arm.connect()
        latch = arm.state()["latch_mask"]
        if ack["torque_mask"] or not latch & LATCH["idle_torque_off"]:
            failures.append(f"a returning host reads torque {ack['torque_mask']:#x}, latches {hat_arm.latches(latch)}")
        failures += self.says("Did the arm fall limp, and is every joint soft now?", "the arm still holds")
        return {"after_us": int(after)}, failures, []

    def has_reboot(self):
        """The board is asked before anybody waits for it: a firmware that has REBOOT restarts now, in a second, and whatever the arm
        does it goes on doing; one that has not says so."""
        arm = self.arm
        answer = arm.do("REBOOT")
        if answer in ("not_in_variant", "unknown_type"):
            raise NotInFirmware("not needed yet: this firmware has no REBOOT, it comes with the update package (B10)")
        if answer != "ok":
            raise BenchStop(f"REBOOT was answered {answer}")
        arm.run(1.0)
        arm.disconnect()
        arm.connect()

    def idle_across_restart(self):
        """The 300 s without a host go on across a restart: the arm holds, the board restarts itself after 200 s, the arm
        still holds and falls limp after 300 s in all. By this computer's clock: never sooner, and later only by what the
        board does not believe of its RTC's oscillator, whose rate this measures. REBOOT is a software restart; the RESET key
        would be a power-on, which begins again."""
        self.has_reboot()
        self.standing()
        arm = self.arm
        self.go(f"THE ARM FALLS by itself {IDLE_US / 6e7:.0f} minutes after this answer, from HOME forward onto the cushion. After "
                f"{REBOOT_AT * IDLE_US / 6e7:.1f} minutes the board restarts and must go on holding. Clear the arm's way and keep a hand near the "
                "forearm at the end. (Ctrl+C: it falls after 5 minutes all the same.) Type wait and Enter ")
        arm.run(0.2)
        arm.beating = False
        quiet, mark = arm.last_heartbeat, arm.mark()      # the item before this one ended with the same event
        arm.run(REBOOT_AT * IDLE_US / 1e6)
        answer = arm.do("REBOOT")
        arm.run(1.0)                      # the board answers first and restarts then
        arm.disconnect()
        before, ack = arm.hello["boot_id"], arm.connect(beating=False)
        failures = [] if answer == "ok" else [f"REBOOT was answered {answer}"]
        if ack["boot_id"] == before:
            failures.append("the board did not restart")
        if ack["torque_mask"] != ALL_SERVOS:
            return {}, failures + [f"after the restart the arm no longer held: torque {ack['torque_mask']:#x}"], []
        arm.state()
        counted = next(at - f["board_us"] / 1e6 for at, name, f in reversed(arm.heard) if name == "STATE") - quiet
        latest = IDLE_US / 1e6 + counted * (1 - RTC_BELIEVED * (1 - RTC_OFF_MOST)) + 1.0
        event = arm.event("idle_torque_off", latest + RESTART_S - (arm.clock.now() - quiet), mark)
        if event is None:
            return {}, failures + [f"the torque did not go off within {arm.clock.now() - quiet:.0f} s: the count began "
                                   "again"], []
        after = next(at for at, name, f in reversed(arm.heard) if f is event) - quiet
        if after < IDLE_US / 1e6 - 0.1:
            failures.append(f"the arm fell EARLY, after {after:.2f} s")
        if after > latest:
            failures.append(f"the torque went off after {after:.2f} s, {latest:.2f} is the latest")
        failures += self.says("Did the arm fall limp, and is every joint soft now?", "the arm still holds")
        arm.disconnect()
        arm.connect()
        return {"after_s": round(after, 3), "reset_reason": ack["reset_reason"], "counted_by_the_rtc_s": round(counted, 3),
                "rtc_rate": round((1 - (after - IDLE_US / 1e6) / counted) / RTC_BELIEVED, 4)}, failures, []


ITEMS = {
    "boot-is-limp": Items.boot_is_limp, "no-probe-ack": Items.no_probe_ack,
    "probe-while-booting": Items.probe_while_booting, "diag-unsigned": Items.diag_unsigned,
    "spare-servo": Items.spare_servo,
    "one-joint-at-a-time": Items.one_joint_at_a_time, "torque-on-in-place": Items.torque_on_in_place,
    "limp-claw": Items.limp_claw, "cycle-time": Items.cycle_time, "servos-asked-directly": Items.servos_asked_directly,
    **{f"stops-in-{m}": (lambda self, m=m: self.stops(m)) for m in KEY_MOTIONS},
    "teleop-without-rows": Items.teleop_without_rows, "rows-without-heartbeats": Items.rows_without_heartbeats,
    "reset-in-motion": Items.reset_in_motion,
    **{f"boot-key-{m}": (lambda self, m=m: self.boot_key(m)) for m in KEY_MOTIONS},
    "dtr-alone": Items.dtr_alone, "servo-cable": Items.servo_cable, "brown-out": Items.brown_out,
    "idle-torque-off": Items.idle_torque_off, "idle-across-restart": Items.idle_across_restart,
}
CASES = tuple(ITEMS) + tuple(LATER)
REFUSED = ("THE TORQUE IS ASKED FOR now, to see that the board refuses it: nothing should move. Hands away from the arm. (Ctrl+C: nothing was asked for.) "
           "Type refuse and Enter ")


def tells(item):
    """What moves in an item, for the line before it."""
    if item not in MOVES:
        return "the arm is not switched on"
    what, paths = MOVES[item]
    return f"{what}; {announce.claw(*paths)}" if paths else what


def announcement(args):
    moving = [i for i in args.items if i in MOVES]
    if not moving:
        return announce.Announcement("The arm is never switched on; your hands change plugs, keys and switches as you are told.", None, announce.BOARD)
    paths = [p for i in moving for p in MOVES[i][1]] or [[(hat_arm.HOME, 0.0)]]
    return announce.Announcement(f"{len(moving)} item{'s' if len(moving) != 1 else ''} with the arm standing, one after the other; before each you read what moves in it. Where your hands were at the arm "
                                 "it asks again before it moves.", announce.claw(*paths), announce.BOARD, "hil")


def run(arm, args, started_at, ask=keyboard.ask, script=__file__, servo_bus=None):
    ack = arm.connect()
    arm.say(hat_link.describe_hello(ack))
    if ack["variant"] != G.VARIANT_PROD:
        raise BenchStop("the checklist signs off the prod image: flash build/prod first")
    arm.powered(ask)
    arm.need_probe_ok()
    arm.compare_clocks()
    ask = arm.asks(ask)
    said = announcement(args)
    if said.word:
        keyboard.go(ask, said.question())
    else:
        arm.say("\n".join(said.lines()))
    if servo_bus is None and args.servo_port:
        def servo_bus():
            return bench_bus.open_bus(args.servo_port)
    items = Items(arm, ask, arm.opener, servo_bus, args.port)

    def finish(summary, _rows):
        arm.need_clock(summary, [i for i in args.items if i in ("teleop-without-rows", "rows-without-heartbeats", "idle-torque-off")])
        for item, why in LATER.items():
            summary["not_run"][item] = f"waits for the update package (spec B, B10): {why}"

    verdict, _summary = hat_arm.cases_run(
        "HIL", script, arm, args, started_at, ask, parameters={"items": list(args.items)}, cases=args.items, every_case=CASES, tells=tells,
        one=lambda item: ITEMS[item](items), between=lambda: arm.state(), finish=finish,
        bar={"read_fail_us": READ_FAIL_US, "idle_us": IDLE_US, "idle_tolerance_us": BAR_IDLE_US,
             "after_hold_ticks": b4.BAR_HOLD_TICKS, "a_stop_ticks_s2": spec.A_STOP_TICKS_S2, "cycle_overruns": 0,
             "cycle_us": BAR_CYCLE_US, "command_us": COMMAND_BAR_US, "dtr_us": DTR_BAR_US, "one_joint_within_ticks": MOVED_WITHIN_TICKS,
             "same_reading": {"ticks": SAME_TICKS, "temperature_c": SAME_TEMP_C, "voltage_dv": SAME_VOLTAGE_DV},
             "rest_ticks": hat_bars.REST_TICKS})
    if arm.torque_mask:
        if items.near:
            items.go(announce.again("It glides back to HOME in 3 s; after that comes its last question.", "home"))
        arm.finish_session(ask)
    return verdict


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    hat_arm.add_arguments(ap)
    ap.add_argument("--items", type=lambda s: s.split(","), default=list(ITEMS), help=f"of {', '.join(ITEMS)}")
    ap.add_argument("--servo-port", default=None,
                    help="the HAT's other socket, the servo bus's (Windows: COMn), for servos-asked-directly")
    args = ap.parse_args(argv)
    if not set(args.items) <= set(ITEMS):
        ap.error(f"items are {', '.join(ITEMS)}")
    return args


def main(argv=None, opener=None):
    args = parse_args(argv)
    return hat_arm.main(run, args, "HIL", __file__, {"items": list(args.items)}, opener)


if __name__ == "__main__":
    sys.exit(main())
