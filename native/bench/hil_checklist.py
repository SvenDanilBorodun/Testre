# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Bench HIL: what the board does when things go wrong at the arm, item by item (spec B, B09; appendix proofs §2 HIL).

The script says what to do with your hands and judges what the board did. On the ``prod`` image; the arm lies limp for
the first items and stands at HOME for the rest. ``--items`` runs some of them; the verdict is „pass“ only when
every item ran and passed, and three items wait for the firmware's update package (spec B, B10), so until then the
best verdict is „no_bar“ with those three named.

    python native/bench/hil_checklist.py --bench --port COM5 --arm-serial V1-0001 --image-sha256 <app sha256>
"""

from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import b4_link_loss as b4  # noqa: E402
from lib import hat_arm, hat_link  # noqa: E402
from lib.hat_arm import ALL_SERVOS, G, LATCH, STATE_NAME, TICK_US, BenchStop, NotDone  # noqa: E402
from lib.hat_arm import code_name, convert, spec  # noqa: E402

BOOTS = 20
BOOT_ANSWERS_S = 2.0
OPERATOR_S = 30.0                    # how long the operator has for a plug or a switch
READ_FAIL_US = int(spec.READ_FAIL_STOP_S * 1e6)
IDLE_US = spec.T_IDLE_TORQUE_OFF_US
BAR_IDLE_US = 1_000_000
GLIDE = b4.GLIDE_TARGET
KEY_MOTIONS = ("glide", "replay", "teleop", "setpoint")
LATER = {
    "dfu-signature": "an update that is unsigned or signed by a foreign key is refused dfu_signature",
    "passthrough-idle": "unlocked, 5 s without a word, still unlocked: the monitor does not fire",
    "prov-nonces": "1 000 challenges over 20 reboots without a repeated nonce",
}


class Items:
    """Each item: ``(numbers, [failures], raw rows)``; ``NotDone`` when the operator's part did not happen."""

    def __init__(self, arm, ask, opener):
        self.arm, self.ask, self.opener = arm, ask, opener

    # ── helpers ────────────────────────────────────────────────────────────
    def limp(self):
        """The arm limp, as the operator left it (asked first when it still holds)."""
        self.arm.run(0.2)
        if self.arm.state()["torque_mask"]:
            self.arm.release(self.ask)

    def standing(self):
        """The arm at HOME."""
        arm = self.arm
        arm.run(0.2)
        if arm.state()["torque_mask"] != ALL_SERVOS:
            self.ask("The arm energises and glides to HOME. Lay it forward as before a lesson, press Enter ")
            arm.run(0.2)
            arm.ready()
        else:
            arm.clear_latches()
            arm.glide_home()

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

    def judged_stop(self, part, latch):
        self.arm.run(1.5)
        items = hat_arm.newest_motion(self.arm.ring())
        numbers, failures = b4.judge_stop(items, (), 0, latch)
        return numbers, failures, hat_arm.state_rows(part, items, self.arm)

    def refused(self, name, expected, **fields):
        answer = self.arm.do(name, **fields)
        return [] if answer == expected else [f"{name} was answered {answer}, not {expected}"]

    def nothing_came(self, asked):
        """The board showed nothing of what the operator was to do: his answer tells a missed press from a deaf board."""
        if self.ask(f"The board noticed nothing. Did you {asked}? (y/n) ").strip().lower()[:1] == "y":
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
        self.ask("In build/diag: python -m esptool --chip esp32 --port <port> --baud 460800 write-flash @flash_args ; "
                 "then press Enter ")
        try:
            variant = arm.connect(within_s=15)["variant"]
        except BenchStop:
            variant = None
        arm.disconnect()
        self.ask("Now the same in build/prod, then press Enter ")
        back = arm.connect(within_s=15)["variant"]
        if back != G.VARIANT_PROD:
            raise BenchStop("the prod image is not back on the board")
        failures = [] if variant == G.VARIANT_DIAG else [f"the unsigned diag image does not run: variant {variant}"]
        return {"variant": variant}, failures, []

    def _wrong_servo(self, what, expected):
        self.limp()
        arm = self.arm
        self.ask(f"12 V off. Put {what} in the claw's place (servo 6), 12 V on, press RESET, then Enter ")
        arm.disconnect()
        ack = arm.connect()
        code = code_name(ack["probe_code"])
        failures = self.refused("ENERGISE", "provision_fault")
        if code == "ok" or expected not in (None, code):
            failures.append(f"the probe says {code}" + (f", not {expected}" if expected else ""))
        if arm.state()["torque_mask"]:
            failures.append("a servo is torqued")
        self.ask("12 V off. Put the arm's own servo back, 12 V on, press RESET, then Enter ")
        arm.disconnect()
        if code_name(arm.connect()["probe_code"]) != "ok":
            raise BenchStop("the arm's own servos do not pass the probe any more")
        return {"probe": code, "servos": [code_name(s["fp_code"]) for s in ack["servos"]]}, failures, []

    def spare_servo(self):
        """A servo nobody provisioned: the arm stays limp."""
        return self._wrong_servo("a servo as it came from the shop", None)

    def servo_without_torque(self):
        """The leader's setting on a follower's servo (Max_Torque_Limit 0)."""
        return self._wrong_servo("a servo provisioned with Max_Torque_Limit 0 (the leader's value)", "max_torque")

    # ── the arm at HOME ────────────────────────────────────────────────────
    def cycle_time(self):
        """Half a minute of motion: the bus cycle fits its 10 ms."""
        self.standing()
        arm = self.arm
        mark = arm.mark()
        for _ in range(3):
            arm.play(hat_arm.replay_points(), G.TRAJ_PURPOSE_REPLAY)
        health = arm.named("HEALTH", mark)
        out = {"max_cycle_us": max(h["max_cycle_us"] for h in health), "healths": len(health)}
        out.update({key: sum(h[key] for h in health) for key in ("cycle_overruns", "bus_missed", "bus_corrupt")})
        failures = [f"{out['cycle_overruns']} cycles ran over their 10 ms"] if out["cycle_overruns"] else []
        return out, failures, []

    def reset_in_motion(self):
        """The RESET key in a glide: the servos hold, the board comes back, adopts them and moves nothing."""
        self.standing()
        arm = self.arm
        boot_id = arm.hello["boot_id"]
        self.ask("Tap the RESET key while the arm moves; press Enter to start the glide ")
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
            failures.append(f"after the restart: state {STATE_NAME.get(ack['kernel_state'])}, torque "
                            f"{ack['torque_mask']:#x}")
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
        """The BOOT key's level pulled low in a motion (by the operator told ``before``, or by ``in_motion``) and high
        again by ``let_go``."""
        arm = self.arm
        self.standing()
        before()
        mark = arm.mark()
        self.move(motion)
        in_motion()
        if arm.event("stop_key", hat_arm.REPLAY_S, mark) is None:
            if motion == "dtr":
                return {}, ["the board did not notice DTR alone"], []
            return self.nothing_came("press the BOOT key in the motion")
        numbers, failures, rows = self.judged_stop(motion, "stop_key")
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
                         lambda: self.ask(f"Press the BOOT key while the arm moves ({motion}) and KEEP IT DOWN until "
                                          "told; press Enter to start the motion "),
                         lambda: None, lambda: self.ask("Let the BOOT key go, then press Enter "))

    def dtr_alone(self):
        """A foreign program that asserts DTR alone pulls IO0 low: a hold and a latch, never a motion."""
        ser = self.arm.ser

        def level(low):
            ser.dtr = low

        try:
            return self._key("dtr", lambda: None, lambda: (self.arm.run(2.0), level(True)), lambda: level(False))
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
        return {"board_survived": alive, "torque_mask": torqued,
                "latches": hat_arm.latches(states[-1]["latch_mask"])}, failures, []

    def idle_torque_off(self):
        """300 s without a heartbeat at HOME: the torque goes off, and a host that returns reads why (owner R5)."""
        self.standing()
        arm = self.arm
        arm.compare_clocks()
        self.ask("In 5 minutes the arm falls limp by itself: clear its way and keep a hand near the forearm at the end. "
                 "Press Enter ")
        arm.run(0.2)
        arm.beating = False
        beat = arm.board_time(arm.last_heartbeat)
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
        return {"after_us": int(after)}, failures, []


ITEMS = {
    "boot-is-limp": Items.boot_is_limp, "no-probe-ack": Items.no_probe_ack,
    "probe-while-booting": Items.probe_while_booting, "diag-unsigned": Items.diag_unsigned,
    "spare-servo": Items.spare_servo, "servo-without-torque": Items.servo_without_torque,
    "cycle-time": Items.cycle_time, "reset-in-motion": Items.reset_in_motion,
    **{f"boot-key-{m}": (lambda self, m=m: self.boot_key(m)) for m in KEY_MOTIONS},
    "dtr-alone": Items.dtr_alone, "servo-cable": Items.servo_cable, "brown-out": Items.brown_out,
    "idle-torque-off": Items.idle_torque_off,
}
CASES = tuple(ITEMS) + tuple(LATER)


def run(arm, args, started_at, ask=input, script=__file__):
    ack = arm.connect()
    arm.say(hat_link.describe_hello(ack))
    if ack["variant"] != G.VARIANT_PROD:
        raise BenchStop("the checklist signs off the prod image: flash build/prod first")
    arm.need_probe_ok()
    arm.compare_clocks()
    ask(hat_arm.READY_QUESTION)
    items = Items(arm, ask, arm.opener)
    summary, rows = hat_arm.run_cases(arm, args.items, lambda item: ITEMS[item](items), lambda: arm.state())
    for item, why in LATER.items():
        summary["not_run"][item] = f"waits for the update package (spec B, B10): {why}"
    verdict = hat_arm.verdict_of(summary, CASES)
    hat_arm.write_record(
        "HIL", script, arm, args, started_at, parameters={"items": list(args.items)}, summary=summary,
        bar={"read_fail_us": READ_FAIL_US, "idle_us": IDLE_US, "idle_tolerance_us": BAR_IDLE_US,
             "after_hold_ticks": b4.BAR_HOLD_TICKS, "a_stop_ticks_s2": spec.A_STOP_TICKS_S2, "cycle_overruns": 0},
        verdict=verdict, tables={"ring": (hat_arm.STATE_HEADER, rows)})
    if arm.torque_mask:
        arm.finish_session(ask)
    return verdict


def main(argv=None, opener=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    hat_arm.add_arguments(ap)
    ap.add_argument("--items", type=lambda s: s.split(","), default=list(ITEMS), help=f"of {', '.join(ITEMS)}")
    args = ap.parse_args(argv)
    if not set(args.items) <= set(ITEMS):
        ap.error(f"items are {', '.join(ITEMS)}")
    return hat_arm.main(run, args, "HIL", __file__, {"items": list(args.items)}, opener)


if __name__ == "__main__":
    sys.exit(main())
