# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""One bench sitting, step by step (spec B, B17). The pages are ``native/bench/sittings/``.

    python native/bench/sitting.py rig        the first time: the arm, the ports, the supply (kept in rig.json)
    python native/bench/sitting.py 1          sitting 1: what is done, what is next; „go" starts the next step
    python native/bench/sitting.py 1 --list   only the list
    python native/bench/sitting.py 1 --page   the page to print (``sittings/1.md``)
    python native/bench/sitting.py changed    the arm is not what it was (a servo, a cable, the supply, a printed part): measure again

Every step is one of the bench's programs. This one only knows their order, starts them with the rig's own words, says which image
belongs on the board (and flashes it) and where SW1 has to stand, and reads the records to know what is done for THIS arm and THIS
image. So a sitting can stop after any step, or in the middle of one, and go on another day: a step's cases that are recorded
are not run again, and one that was broken off is not done. A step some later ones rest on holds them back while it is failed or open.

It never moves anything itself, and every command it starts is printed first: the page's list works without it. What moves, how far
and how fast, and what Ctrl+C does, are the words of the program that does it (``announcement_of``), here and on the page.
"""

from __future__ import annotations

import argparse
import functools
import importlib
import json
import os
import subprocess
import sys
from typing import Callable, NamedTuple

BENCH = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BENCH)

import b4_link_loss as b4  # noqa: E402
import b5_stall_smoothness as b5  # noqa: E402
import b10_seam as b10  # noqa: E402
import b12_teleop_lag_v1 as b12  # noqa: E402
import b13_windows_soak as b13  # noqa: E402
import flash_image  # noqa: E402
import hil_checklist as hil  # noqa: E402
import vr11_joint4 as vr11  # noqa: E402
import x1_planner as x1  # noqa: E402
import x2_inner_loop as x2  # noqa: E402
import x3_replay_parity as x3  # noqa: E402
import x4_jumps as x4  # noqa: E402
import x5_stops as x5  # noqa: E402
import x6_stall_at_speed as x6  # noqa: E402
import x8_noise_heat as x8  # noqa: E402
import x9_cycle_time as x9  # noqa: E402
import x10_dead_zone as x10  # noqa: E402
import x12_leader_noise as x12  # noqa: E402
from lib import announce, keyboard, record, records, trial  # noqa: E402

RIG = os.path.join(BENCH, "rig.json")
USB, ESP32 = "set-up position (the servo bus on the HAT's servo socket)", "ESP32 position"
SW1_WORD = {USB: "set-up", ESP32: "esp32"}
RIG_QUESTIONS = (
    ("arm_serial", "The arm's serial number, from its sticker (e.g. V1-0001)"),
    ("board_port", "The COM port of the HAT's ESP32 socket (Device Manager, Ports; e.g. COM5)"),
    ("servo_port", "The COM port of the HAT's servo socket (e.g. COM6)"),
    ("supply", "The 12 V supply (volts, amperes, plug, fuse; e.g. 12 V 10 A, XT60, 15 A)"),
    ("pc_model", "This computer's model"),
    ("os_build", "Its Windows build (winver)"),
    ("cpu", "Its processor"),
    ("ram_gb", "Its memory in GB (a number)"),
    ("power", "Its power: mains or battery"),
)
LATER_QUESTIONS = (("gauge", "The force gauge (model, range, resolution), or Enter"),
                   ("leader_port", "The COM port of the leader's own adapter, or Enter while there is no leader"))


class Step(NamedTuple):
    name: str                        # one word, printed and used by --only
    what: str                        # what happens, for the page and the screen
    minutes: int
    sw1: str | None                  # where the switch stands (None: no matter)
    image: str | None                # what the board runs (None: no matter)
    command: Callable                # (rig, cases left) -> the program and its own arguments
    left: Callable                   # (docs, rig) -> what is not recorded yet: a list, empty when the step is done
    see: str                         # what he sees when it is right
    otherwise: str                   # what to do when it is not
    holds_back: tuple = ()           # the steps that must be done before this one, of any sitting
    hands: str = ""                  # what he plugs or takes away before it
    needed: Callable = lambda docs, rig: None     # None, or why this arm does not need it


class Sitting(NamedTuple):
    title: str
    about: str
    table: tuple                     # what lies on the table
    plugs: tuple                     # what is plugged where
    steps: list


# ── what is done ────────────────────────────────────────────────────────────
def cases(gate, every_case, image=None, **parameters):
    """Every case recorded without a failure, for this arm (and this image)."""
    def left(docs, rig):
        version = None if image is None else rig["versions"].get(image)
        if image is not None and version is None:
            return list(every_case)
        return records.left(of_build(docs, gate, rig, image, **parameters), every_case)
    return left


def of_build(docs, gate, rig, image, **parameters):
    """The gate's records of the very build that lies in the images' folder under ``image`` (None: of any)."""
    build = (None,) if image is None else (rig["versions"].get(image), rig["hashes"].get(image, ""), rig.get("commits", {}).get(image, ""))
    return records.of(docs, gate, rig["arm_serial"], *build, **parameters)


def once(gate, arm=None, any_verdict=False, complete=False, image=None, **parameters):
    """One record of the gate that came to its end (``records.whole``) and did not fail (``complete``: that passed)."""
    def left(docs, rig):
        found = [d for d in (of_build(docs, gate, rig, image, **parameters) if arm is None else records.of(docs, gate, arm, **parameters)) if records.whole(d)]
        wrong = () if any_verdict else ("fail", "no_bar") if complete else ("fail",)
        return [] if any(d["verdict_by_script"] not in wrong for d in found) else [gate]
    return left


def both(*several):
    return lambda docs, rig: [x for left in several for x in left(docs, rig)]


RESTART = "idle-across-restart"


def warm_left(docs, rig):
    """The restart item a second time, now that the board is warm."""
    n = sum(RESTART in d["summary"].get("cases", {}) and RESTART not in d["summary"]["not_run"] for d in of_build(docs, "HIL", rig, "prod"))
    return [RESTART] if n < 2 else []


def has_reboot(docs, rig):
    return "this firmware has no REBOOT yet (it comes with the update package, B10)" if RESTART in records.not_in_firmware(
        of_build(docs, "HIL", rig, "prod")) else None


def weight_of(docs, rig):
    found = records.of(docs, "C0", rig["arm_serial"])
    return found[-1]["summary"] if found else None


def light_enough(docs, rig):
    """The payloads, and X1, X2, X4, X5, whose places load the shoulder as the far reach does; X6 and the trials are nothing without them."""
    found = weight_of(docs, rig)
    return None if found is None or found["falls_and_payloads"] else \
        f"the arm weighs {found['arm_g']:.0f} g, more than 1100: not run; tell the build session"


def capped(docs, rig):
    """X1's second run at 254 is for an arm whose register 85 caps the first."""
    most = x1.maximum_of(docs, rig["arm_serial"])
    return light_enough(docs, rig) or "register 85 of this arm does not cap anything" if most is None or most >= 254 else None


# ── the steps ───────────────────────────────────────────────────────────────
def on_servos(program, *own):
    """A program of today's driver, over the HAT's servo socket."""
    return lambda rig, left: [program, *own, "--bench", "--port", rig["servo_port"]]


def on_board(program, *own, option=None, every=(), bench=True):
    """A program that talks to the board; ``option`` takes the cases that are left, unless they are all of them."""
    def command(rig, left):
        chosen = [option, ",".join(left)] if option and left and list(left) != list(every) else []
        return [program, *own, *(["--bench"] if bench else []), "--port", rig["board_port"], *chosen]
    return command


def holds(pose, grams, name):
    words = pose.split()
    recorded = words[0] if len(words) == 1 else [float(w) for w in words]

    def left(docs, rig):
        found = records.holds(docs, rig["arm_serial"], recorded, float(grams))
        return [] if any(d["verdict_by_script"] == "pass" for d in found) else [name]
    return Step(name, f"holds {grams} g at {pose if len(words) == 1 else 'the far reach'} for 2 minutes", 5, USB, None,
                on_servos("rg_h1_hold_home.py", "--part", "hold", "--hold-s", "120", "--pose", *words, "--payload-g", str(grams)), left,
                "a live line a second, no STOP RULE; then the glide home",
                "STOP RULE CROSSED: a hand under the forearm, 12 V off, Ctrl+C once. Then no heavier weight; go on with the next pose only "
                "if this was not HOME", needed=light_enough)


FAR = "0 2.2817 2.5542 -1.8433 0"
LIMP_ITEMS = ("probe-while-booting", "boot-is-limp", "no-probe-ack", "diag-unsigned", "spare-servo")
# What must hold before the board moves the arm in anything else: each joint is the one it says, and every stop stops.
FIRST_ITEMS = ("one-joint-at-a-time", "torque-on-in-place", "limp-claw", *(i for i in hil.ITEMS if i.startswith(("stops-in-", "boot-key-"))),
               "teleop-without-rows", "rows-without-heartbeats")
OTHER_ITEMS = tuple(i for i in hil.ITEMS if i not in LIMP_ITEMS + FIRST_ITEMS)
WRITE_DOWN = "write down what you saw and go on: the record keeps the numbers"


OUT = "12 V off. The arm's servo cable out of the HAT, ONLY the loose {} in, lying free with nothing on its horn. 12 V on"
BACK = "12 V off. The loose servo out, THE ARM'S SERVO CABLE BACK INTO THE HAT. 12 V on"


def loose(model, what, minutes, words, program, own, gate, **more):
    serial = f"loose-STS{model}"
    return Step(f"loose-{model}-{what}", f"one loose STS{model} alone on the bus: {words}", minutes, USB, None,
                lambda rig, left: [program, *own, "--bench", "--port", rig["servo_port"], "--arm-serial", serial],
                once(gate, arm=serial), "a record", "exactly one servo on the bus?", hands=OUT.format(f"STS{model}"), **more)


def chain(steps):
    """Each of them waits for the one before, the first for the two hours at HOME."""
    out = []
    for step in steps:
        out.append(step._replace(holds_back=(out[-1].name if out else "two-hours",)))
    return out


def x_step(name, module, image, minutes, what, **more):
    program = os.path.basename(module.__file__)
    return Step(name, what, minutes, ESP32, image, on_board(program, option="--cases", every=module.CASES), cases(module.GATE, module.CASES, image), "ends with "
                "„verdict by script“ and a record", WRITE_DOWN, **more)


def with_leader(name, module, minutes, what, see, *own, **more):
    program = os.path.basename(module.__file__)
    return Step(name, what, minutes, ESP32, "prod", lambda rig, left: [program, *own, "--bench", "--port", rig["board_port"], "--leader-port",
                                                                       rig.get("leader_port") or "auto"],
                lambda docs, rig: [] if any(records.whole(d) and (d["verdict_by_script"] != "no_bar" or module is b12 and d["summary"]["runs"] == b12.RUNS)
                                            for d in records.of(docs, module.GATE, rig["arm_serial"], **more)) else [module.GATE],
                see, WRITE_DOWN, holds_back=("limp", "checklist"))


SITTINGS = {
    1: Sitting("The limp arm", "Nothing moves by itself today. You learn whether this arm is built as drawn and whether the board hears its servos.", (
        "the arm, lying down, its jig, and a cushion", "a kitchen or parcel scale (1 g), a caliper, a protractor",
        "one loose STS3215 and one loose STS3250, new from the shop, with their cables"), (
        "12 V supply: into the HAT's XT60 plug, nowhere else. Its round jack and its screw terminal stay empty",
        "the arm's servo cable: into the HAT", "USB cable 1: computer to the HAT's ESP32 socket", "USB cable 2: computer to the HAT's servo socket",
        "the slide switch SW1: the program says where, only while the arm lies limp"), [
        Step("weigh", "the arm on the scale, no cable, no power", 20, None, None, lambda rig, left: ["vr_checks.py", "--manual", "C0"],
             once("C0"), "a weight between 600 and 2000 g", "above 1100 g: the falls, the payloads and the motions that stretch it out are left out by themselves"),
        Step("order", "you turn each limp joint by hand, no key: which servo moved, which way", 8, USB, None,
             on_servos("vr_checks.py", "--gate", "VR1", "--gate", "VR3"), both(once("VR1"), once("VR3")), "VR1 pass, VR3 pass",
             "STOP. Do not energise this arm. Call the build session"),
        Step("windows", "the arm on its jig: what provisioning would write, and what is in the servos", 5, USB, None,
             on_servos("vr_checks.py", "--gate", "VR4"), once("VR4"), "a record without „stopped_by“", "STOP. Call the build session"),
        Step("registers", "reads every register of the six servos, and the board's chip", 3, USB, None,
             lambda rig, left: ["b9_register_dump.py", "--servos", "arm", "--hat-port", rig["board_port"], "--bench", "--port", rig["servo_port"]],
             once("B9", servos="arm"), "6 servo(s) dumped", "is the 12 V on, SW1 in the set-up position?"),
        Step("measures", "caliper at joint 1's axis, protractor at the open claw", 8, USB, None,
             on_servos("vr_checks.py", "--gate", "VR9", "--gate", "VR16"), both(once("VR9"), once("VR16")), "VR9 pass, VR16 pass", WRITE_DOWN),
        *[step for model in ("3215", "3250") for step in (
            loose(model, "registers", 5, "its registers as the shop sends it", "b9_register_dump.py", ("--servos", "loose"), "B9"),
            loose(model, "goal", 4, "does a goal write switch it on by itself", "b7_goal_write_autotorque.py", (), "B7"),
            *([loose(model, "number", 2, "it gets the number 6, for the checklist's „spare servo“", "spare_number.py", (), "SPARE-NUMBER",
                     holds_back=("loose-3215-registers", "loose-3215-goal"))] if model == "3215" else []))],
        Step("echo", "10 000 echoes over the USB cable", 3, ESP32, "diag", on_board("s13c_echo_latency.py", bench=False), once("S13c", image="diag"),
             "none lost, p99 under 5 ms", "another USB cable, no hub; once more; then " + WRITE_DOWN, hands=BACK),
        Step("ports", "2 000 times open and close: does the board restart", 20, ESP32, "diag", on_board("b3_port_open_reset.py", bench=False),
             once("B3", image="diag"), "0 resets in „deasserted“", WRITE_DOWN),
        Step("bus", "the servo bus's timing; the second half you move the limp arm by hand", 20, ESP32, "diag",
             on_board("b1_bus_timing.py", bench=False), once("B1", image="diag"), "missed 0, corrupt 0 or 1", "missed replies: 12 V on, every servo cable "
             "seated? once more; then STOP: the arm must not move on a bus that loses replies", hands="The arm's servo cable is in the HAT"),
        Step("checklist-limp", "the checklist's first items, the arm limp", 25, ESP32, "prod", on_board("hil_checklist.py", option="--items"),
             cases("HIL", LIMP_ITEMS, "prod"), "every item ok", "a servo that is stiff on a limp board: 12 V off, call the build session",
             holds_back=("loose-3215-number",)),
    ]),
    2: Sitting("The arm moves for the first time", "Today's driver, not the board, energises the arm, holds HOME for two hours and lets it fall three times.", (
        f"the arm clamped to the table, a flat cushion where it falls (at most {announce.CUSHION_CM} cm), the camera tower taken off, {announce.FREE_CM} cm free all "
        "round", "a phone on a stand that films at 60 pictures a second",
        "a clock; something to read: you stay beside the arm for the two hours"), (
        "as in sitting 1; SW1 in the set-up position the whole time", "USB cable 1 may stay out today"), [
        Step("pull-in", "you lay it twice; each time it comes under power and glides to HOME", 15, USB, None, on_servos("pull_in_check.py"),
             once("PULL-IN", any_verdict=True), "two glides to HOME", "a joint more than 4 ticks outside its window: write it down; no hold today "
             "if the glide was refused twice", holds_back=("order", "windows")),
        Step("two-hours", "two hours at HOME under your eyes, then three falls", 165, USB, None,
             lambda rig, left: ["rg_h1_hold_home.py", *(["--part", "hold"] if left == ["hold only"] else []), "--bench", "--port",
                                rig["servo_port"]],
             lambda docs, rig: [] if any(d["verdict_by_script"] == "pass" for d in records.holds(docs, rig["arm_serial"], "home", 0.0)
                                         if d["parameters"]["hold_s"] >= 7200) else
             (["hold only"] if light_enough(docs, rig) else ["hold and falls"]),
             "a live line a second for two hours", "STOP RULE CROSSED: a hand under the forearm, 12 V off, Ctrl+C once, wait for „record:“. The "
             "sitting ends there; call the build session", holds_back=("pull-in", "weigh")),
    ]),
    3: Sitting("The board moves the arm", "The checklist first: every stop must stop. Then short motions that show how the servos really move.", (
        f"the arm clamped to the table, a flat cushion where it falls (at most {announce.CUSHION_CM} cm), the camera tower taken off, {announce.FREE_CM} cm free all "
        "round",
        "a padded block that joints 2 and 3 can run into", "a meter in the 12 V line that shows amperes, and an infrared thermometer",
        "a hand under the forearm whenever the program asks for it"), (
        "as in sitting 1, both USB cables", "SW1: the program says when; only beside a limp, lying arm. DO NOT GLUE IT YET"), [
        Step("stress", "ten minutes of hard motion; watch the meter and the plug", 15, USB, None, on_servos("b2_power.py", "--profile", "stress"),
             once("B2b", complete=True), "no reset, 10.8 V at least", "a reset: the supply or its cable. STOP, call the build session",
             holds_back=("pull-in",)),
        *[Step(f"blocked-{j}", f"joint {j} runs slowly into a padded block", 6, USB, None,
               on_servos("b2_power.py", "--profile", "blocked", "--joint", str(j)), once("B2c", joint=j), "the joint stops at the pad, no other servo "
               "resets", "not blocked: the pad must stand within 23 degrees; once more", holds_back=("stress",)) for j in (2, 3)],
        Step("checklist", "the checklist with the arm standing: each joint, and every stop", 22, ESP32, "prod",
             on_board("hil_checklist.py", option="--items"), cases("HIL", FIRST_ITEMS, "prod"), "every item ok", "one joint moves another's way, "
             "or a stop does not stop: STOP, 12 V off, call the build session", holds_back=("pull-in", "bus", "checklist-limp")),
        Step("checklist-rest", "its other items: SW1, a cable, the 12 V, the two times five minutes", 24, ESP32, "prod",
             lambda rig, left: ["hil_checklist.py", "--servo-port", rig["servo_port"], "--bench", "--port", rig["board_port"], "--items",
                                ",".join(left)],
             cases("HIL", OTHER_ITEMS, "prod"), "every item ok", WRITE_DOWN, holds_back=("checklist",)),
        Step("link-loss", "the computer goes away while the arm moves; you pull the cable twice", 6, ESP32, "prod",
             on_board("b4_link_loss.py", option="--cases", every=b4.CASES), cases("B4", b4.CASES, "prod"), "every stop 1.0 s after the last word", "the arm runs on: "
             "12 V off. STOP", holds_back=("checklist",)),
        Step("stalls", "the computer stalls", 4, ESP32, "prod", on_board("b5_stall_smoothness.py"),
             lambda docs, rig: [] if not cases("B5", b5.CASES, "prod")(docs, rig) else ["all"], "every case ok", WRITE_DOWN,
             holds_back=("checklist",)),
        Step("edge", "joints 2 and 3 at the end of their map; the last run is at full speed", 5, ESP32, "prod",
             on_board("b10_seam.py", option="--cases", every=b10.CASES), cases("B10", b10.CASES, "prod"), "refused at the stop, under 128 ticks of overshoot",
             "„past the end of its map“: write the degrees down, never energise it there", holds_back=("checklist",)),
        Step("wrist", "joint 4 at 110 degrees either way: does anything touch", 3, ESP32, "prod", on_board("vr11_joint4.py"),
             lambda docs, rig: [] if not cases("VR11", vr11.CASES, "prod")(docs, rig) else ["both"], "nothing touches", WRITE_DOWN,
             holds_back=("checklist",)),
        x_step("planner-50", x1, "bench-50", 6, "every joint alone: ramps and jumps", holds_back=("checklist",), needed=light_enough),
        x_step("dead-zone", x10, "bench-50", 6, "steps of one to five ticks: you see nothing move", holds_back=("checklist",)),
        x_step("planner-150", x1, "bench-150", 6, "the same ramps and jumps", holds_back=("planner-50",), needed=light_enough),
        x_step("planner-0", x1, "bench-0", 6, "the same, as hard as the servos can", holds_back=("planner-150",), needed=light_enough),
        Step("planner-254", "the same, as hard as it may ship", 6, ESP32, "bench-254", on_board("x1_planner.py", option="--cases", every=x1.CASES),
             cases("X1", x1.CASES, "bench-254", trial=None), "at the end „planner: vc“ or „planner: none“", "„can not tell“: go on; the build session "
             "reads the raw data", holds_back=("planner-150",), needed=light_enough),
        Step("trial-85-set", "raises the servos' own acceleration limit for a trial", 3, USB, None,
             lambda rig, left: ["trial_registers.py", "set", "acc85", "--bench", "--port", rig["servo_port"]],
             lambda docs, rig: [] if not trial_85_left(docs, rig) or open_trial(rig) == "acc85" else ["set"], "„LEAVE THE 12 V ON“",
             "run it again", holds_back=("planner-254",), needed=capped),
        Step("trial-85-run", "the ramps with it", 6, ESP32, "bench-254", on_board("x1_planner.py", "--trial", "acc85", option="--cases", every=x1.CASES),
             lambda docs, rig: trial_85_left(docs, rig), "as before", WRITE_DOWN, holds_back=("trial-85-set",), needed=capped),
        Step("trial-85-back", "puts the old value back; you switch the 12 V off and on once", 4, USB, None,
             lambda rig, left: ["trial_registers.py", "restore", "--bench", "--port", rig["servo_port"]],
             lambda docs, rig: ["restore"] if open_trial(rig) == "acc85" else [], "„The trial is closed“", "run it again until it says so; nothing "
             "else starts before", needed=capped),
        x_step("loops", x2, "bench-254", 9, "every joint swings in three poses", holds_back=("planner-254",), needed=light_enough)._replace(
            left=lambda docs, rig: x2.cases_left(docs, rig["arm_serial"])),
        x_step("stops-254", x5, "bench-254", 3, "stops from 1, 2 and 3 rad/s; how far the claw runs on is yours to decide", holds_back=("loops",), needed=light_enough),
        x_step("jumps-254", x4, "bench-254", 4, "the stream jumps; listen for a knock", holds_back=("loops",), needed=light_enough),
        x_step("stall-254", x6, "bench-254", 2, "the stream ends at full speed", holds_back=("loops",), needed=light_enough),
        Step("trial-p16-set", "LeRobot's position gain for a trial", 3, USB, None,
             lambda rig, left: ["trial_registers.py", "set", "p16", "--bench", "--port", rig["servo_port"]],
             lambda docs, rig: [] if not trial_p16_left(docs, rig) or open_trial(rig) == "p16" else ["set"], "„LEAVE THE 12 V ON“", "run it again",
             holds_back=("loops",), needed=light_enough),
        Step("trial-p16-run", "the swings with it", 9, ESP32, "bench-254", on_board("x2_inner_loop.py", "--trial", "p16", option="--cases", every=x2.CASES),
             lambda docs, rig: trial_p16_left(docs, rig), "softer than before; no bar", WRITE_DOWN, holds_back=("trial-p16-set",),
             needed=light_enough),
        Step("trial-p16-back", "puts the old value back; you switch the 12 V off and on once", 4, USB, None,
             lambda rig, left: ["trial_registers.py", "restore", "--bench", "--port", rig["servo_port"]],
             lambda docs, rig: ["restore"] if open_trial(rig) == "p16" else [], "„The trial is closed“", "run it again until it says so; nothing "
             "else starts before", needed=light_enough),
        x_step("stops-254t", x5, "bench-254t", 3, "the tracker brakes; the same question", holds_back=("loops",), needed=light_enough),
        x_step("jumps-254t", x4, "bench-254t", 4, "the stream jumps; listen for a knock", holds_back=("loops",), needed=light_enough),
        x_step("stall-254t", x6, "bench-254t", 2, "the stream ends at full speed", holds_back=("loops",), needed=light_enough),
        x_step("cycle-254t", x9, "bench-254t", 2, "how long the board's cycle takes", holds_back=("checklist",)),
    ]),
    4: Sitting("Load, force, noise and heat", "How much the arm carries, how hard the claw presses, how loud and how warm it gets.", (
        "bags of 20, 50 and 100 g, weighed, and tape", "the force gauge in a vise in front of the claw",
        f"a sound meter (or a phone with a sound meter app) on a stand, {x8.MICROPHONE_CM} cm from the middle of the arm's base, at its side, where the claw does "
        "not come: it must not move between the two half hours", f"the arm clamped to the table, the flat cushion, the tower off, {announce.FREE_CM} cm free all round",
        "a quiet room for the two half hours"), (
        "as in sitting 1, both USB cables", "after this sitting, and not before, SW1 is glued in the ESP32 position"), [
        *chain([holds("home", g, f"home-{g}g") for g in (0, 20, 50, 100)]),
        *chain([holds("stretched", g, f"stretched-{g}g") for g in (0, 20, 50, 100)]),
        *chain([holds(FAR, g, f"far-{g}g") for g in (0, 20, 50)]),
        Step("pinch", "the claw presses the force gauge in its vise", 20, USB, None,
             lambda rig, left: ["pf1_pinch_force.py", "--point", "claw", "--gauge", rig.get("gauge") or "unknown", "--bench", "--port",
                                rig["servo_port"]],
             lambda docs, rig: [] if any(d["summary"].get("point") == "claw" and d["summary"].get("fit") for d in
                                         records.of(docs, "PF-1", rig["arm_serial"])) else ["claw"],
             "a force at two levels at least", "STOP RULE: 12 V off; " + WRITE_DOWN, holds_back=("pull-in",)),
        x_step("noise-50", x8, "bench-50", 33, "half an hour of motion; type the sound level when asked", holds_back=("checklist",))._replace(
            command=on_board("x8_noise_heat.py"), left=lambda docs, rig: [] if not cases("X8", x8.CASES, "bench-50")(docs, rig) else ["all"]),
        x_step("noise-254", x8, "bench-254", 33, "the same half hour, the sound meter at the same place", holds_back=("noise-50",))._replace(
            command=on_board("x8_noise_heat.py"), left=lambda docs, rig: [] if not cases("X8", x8.CASES, "bench-254")(docs, rig) else ["all"]),
        Step("warm-restart", "the five minutes across a restart, now that the board is warm", 7, ESP32, "prod",
             on_board("hil_checklist.py", "--items", RESTART), warm_left, "the arm falls after 5 minutes to 5 minutes 16",
             "it falls before 5 minutes: write the second down", holds_back=("checklist-rest",), needed=has_reboot),
    ]),
    5: Sitting("With the leader arm", "Waits until the leader is built (README, section 16). Everything runs on the slowest Windows 11 laptop there is.", (
        "the follower clamped to the table, the camera tower taken off", "the leader beside it, built, its ids and limits written (README, section 16)",
        "the laptop on its mains cable, no other program open"), (
        "the follower as in sitting 1, SW1 in the ESP32 position, only USB cable 1", "the leader: its OWN adapter, its OWN 6 V supply, its own USB cable. "
        "NEVER 12 V: it destroys its servos"), [
        Step("leader-sample", "one loose leader servo (ST3215-C001) alone on the leader's adapter: its registers", 3, None, None,
             lambda rig, left: ["b9_register_dump.py", "--servos", "loose", "--bench", "--port", rig.get("leader_port") or "COM?", "--arm-serial",
                                "C001-sample"],
             once("B9", arm="C001-sample"), "a record", "exactly one servo, 6 V?"),
        Step("limp", "is the leader limp also when its torque is on: you move each joint twice", 20, None, None,
             lambda rig, left: ["leader_limp_check.py", "--bench", "--port", rig.get("leader_port") or "COM?"],
             lambda docs, rig: [] if any(d["verdict_by_script"] != "fail" and len(d["summary"].get("servos", ())) == 6 for d in docs
                                         if d["gate"] == "LEADER-LIMP") else ["LEADER-LIMP"],
             "no joint resists", "a joint resists: STOP, the leader's supply off, call the build session"),
        with_leader("evenness-timer", x12, 14, "one minute on the table, half a minute in the hand, ten minutes of slow motion", "pass, or numbers",
                    "--relay-tick", "timer", relay_tick="timer"),
        with_leader("evenness-state", x12, 14, "the same with the other clock", "pass, or numbers", "--relay-tick", "state", relay_tick="state"),
        with_leader("lag", b12, 5, "three times a minute of free teleoperation", "a lag per joint"),
        with_leader("parity", x3, 10, "you do ten things of 20 seconds; then the arm repeats them alone", "pass, or numbers"),
        with_leader("soak", b13, 122, "two hours, half of it teleoperation; this window minimised", "no port goes away"),
    ]),
}


def open_trial(rig):
    """The open trial's name, or None; a note nobody can read ends the sitting with what to do (``trial.check``)."""
    try:
        found = trial.note(rig.get("records_dir"))
    except (OSError, ValueError):
        trial.check(None, rig.get("records_dir"))
        raise
    return None if found is None else found["trial"]


def trial_85_left(docs, rig):
    return cases("X1", x1.CASES, "bench-254", trial="acc85")(docs, rig)


def trial_p16_left(docs, rig):
    return x2.cases_left(docs, rig["arm_serial"], "p16")


# ── the runner ──────────────────────────────────────────────────────────────
def load_rig(path=RIG):
    try:
        with open(path, encoding="utf-8") as fh:
            rig = json.load(fh)
    except (OSError, ValueError):
        return None
    return rig if all(rig.get(key) for key, _q in RIG_QUESTIONS) else None


def ask_rig(ask, path=RIG):
    """The rig's own words, asked once; Enter keeps what is there."""
    try:
        with open(path, encoding="utf-8") as fh:
            rig = json.load(fh)
    except (OSError, ValueError):
        rig = {}
    for key, question in (*RIG_QUESTIONS, *LATER_QUESTIONS):
        while True:
            said = ask(f"{question}{f' [{rig[key]}]' if rig.get(key) else ''}: ").strip() or rig.get(key, "")
            if key == "ram_gb":
                try:
                    said = float(str(said).replace(",", "."))
                except ValueError:
                    said = ""
            if key == "power" and said not in ("mains", "battery"):
                said = ""
            if said or key in dict(LATER_QUESTIONS):
                rig[key] = said
                break
    if rig["board_port"] == rig["servo_port"]:
        raise SystemExit("the two ports are the same: unplug one of the HAT's cables and see which port goes, then run this again")
    with open(path + ".new", "w", encoding="utf-8") as fh:
        json.dump(rig, fh, indent=2, sort_keys=True)
    os.replace(path + ".new", path)
    return rig


def with_images(rig, images=flash_image.IMAGES):
    """The rig, and what each image in the folder calls itself: ``versions``, ``hashes`` and ``commits`` by the image's name."""
    out = dict(rig, versions={}, hashes={}, commits={})
    for name in ("diag", "prod", "bench-50", "bench-150", "bench-0", "bench-254", "bench-254t"):
        try:
            about = flash_image.manifest(name, images)
        except flash_image.Stop:
            continue
        out["versions"][name], out["hashes"][name] = about["fw_version"], about["app_sha256"]
        out["commits"][name] = about.get("commit", "").removesuffix("-dirty")
    return out


def command_of(step, rig, left):
    """The whole command, the rig's words in it."""
    argv = step.command(rig, left)
    given = set(argv)
    words = [("--arm-serial", rig["arm_serial"]), ("--supply", rig["supply"]), ("--pc-model", rig["pc_model"]), ("--os-build", rig["os_build"]),
             ("--cpu", rig["cpu"]), ("--ram-gb", str(rig["ram_gb"])), ("--power", rig["power"])]
    if step.image:
        words.append(("--image-sha256", rig["hashes"].get(step.image, "")))
    if rig.get("records_dir"):
        words.append(("--records-dir", rig["records_dir"]))
    return argv + [x for name, value in words if name not in given for x in (name, value)]


def printable(argv):
    return "python native/bench/" + " ".join(f'"{a}"' if " " in a or not a else a for a in argv)


def every_step():
    return {step.name: step for sitting in SITTINGS.values() for step in sitting.steps}


def state_of(step, docs, rig):
    """("done" | "not needed" | "waits" | "next", why)."""
    why = step.needed(docs, rig)
    if why:
        return "not needed", why
    if not step.left(docs, rig):
        return "done", ""
    known = every_step()
    before = [s for s in (known[name] for name in step.holds_back) if not s.needed(docs, rig) and s.left(docs, rig)]
    if before:
        return "waits", f"for {', '.join(s.name for s in before)}"
    return "next", ""


def with_reserve(steps):
    """Their minutes, and for each a fifth more, five at most: the smooth way is not the first one."""
    return sum(s.minutes + min(5, -(-s.minutes // 5)) for s in steps)


def overview(number, docs, rig):
    steps = SITTINGS[number].steps
    out, left = [f"Sitting {number}: {SITTINGS[number].title}. Arm {rig['arm_serial']}."], []
    for step in steps:
        word, why = state_of(step, docs, rig)
        if word in ("next", "waits"):
            left.append(step)
        out.append(f"  {word:<10} {step.name:<20} {step.minutes:>3} min  {step.what}" + (f" ({why})" if why else ""))
    minutes = with_reserve(left)
    out.append(f"About {minutes // 60} h {minutes % 60:02d} min are left." if minutes else "Everything of this sitting is recorded.")
    return out


PULL = "Pull the 12 V plug (or its switch) at once when: a joint runs on after a stop, the arm comes at you, something smells or smokes, a cable is " \
       "caught, or a program says so. First a hand under the forearm, if you can: without 12 V the arm falls."
WAITS = "A question that begins with „(The arm is under power“ waits 5 minutes. After that the arm has fallen by itself; answer all the same."
WORDS = "Before the arm moves, comes under power or is let go, the screen says what happens and names a word. Only that word starts it; an Enter alone, or a key " \
        "pressed too early, does nothing."
BY_HAND = {"arm_serial": "V1-0001", "board_port": "COM5", "servo_port": "COM6", "leader_port": "COM7", "gauge": "your gauge", "versions": {}, "hashes": {}}


def announcement_of(step, rig=BY_HAND, left=None):
    """The program's own ``announce.Announcement`` for the command this step starts."""
    argv = step.command(rig, step.left([], rig) if left is None else left)
    program = importlib.import_module(argv[0][:-3])
    return program.announcement(program.parse_args([*argv[1:], *([] if "--arm-serial" in argv else ["--arm-serial", rig["arm_serial"]])]))


@functools.lru_cache(maxsize=None)
def of_the_page(name):
    """The same with the page's own ports and all of its cases: every place on every path is looked at, so it is made once."""
    return announcement_of(every_step()[name])


def ways_out(number):
    """The lines about the 12 V, Ctrl+C and a dead computer for the programs of this sitting, which is not the same for all of them: SW1
    decides who holds the arm."""
    said = [(s, of_the_page(s.name)) for s in SITTINGS[number].steps]
    moving = {a.by for _s, a in said if a.claw is not None}
    out = [PULL] if moving else ["Nothing is under power today but a loose servo. Pull the 12 V plug when something smells, smokes or gets warm."]
    for by, where in ((announce.SERVOS, "SW1 in the set-up position, today's driver"), (announce.ASKS, "SW1 in the set-up position, today's driver"),
                      (announce.BOARD, "SW1 in the ESP32 position, the board")):
        if by in moving:
            names = [s.name for s, a in said if a.claw is not None and a.by == by]
            out.append(f"**{where}** ({', '.join(names)}): {announce.CTRL_C[by]}")
    return out + ([WORDS] if moving else []) + ([WAITS] if announce.BOARD in moving else [])


WAITS_FOR_B10 = (
    f"`{RESTART}` (and with it sitting 4's `warm-restart` and the value BP_IDLE_RTC_PCT) needs a firmware with REBOOT. The program asks the board first and leaves "
    "it out by itself; with that firmware the step comes again.",
    "Three more items of the checklist come with the same package: " + "; ".join(f"`{name}` ({what})" for name, what in hil.LATER.items()) + ".",
)
YOURS = ("**One decision is yours, and it comes here.** After `stops-254` and `stops-254t` the screen says how many centimetres the claw ran on after a stop at full speed, "
         f"beside the numbers that were computed. The program calls that neither good nor bad: you say what is all right (`{x5.DECISION}`). Tell the build session the "
         "number, for example „12 cm are all right“. Until then the new app cannot be released.")


def page(number):
    """The sitting on paper (Markdown): the program's own steps and its programs' own words, so the two never differ."""
    about = SITTINGS[number]
    sure = [s for s in about.steps if s.needed is not capped]
    minutes = with_reserve(sure)
    out = [f"# Sitting {number}: {about.title}", "", about.about, "",
           f"**About {minutes // 60} h {minutes % 60:02d} min.** You can stop after any step, or in the middle of one, and go on another day: what is "
           "recorded is not asked again.", "", "**On the table**", ""]
    out += [f"- {line}" for line in about.table] + ["", "**Plugged in**", ""] + [f"- {line}" for line in about.plugs]
    out += ["", "**The 12 V, and the ways out. Read this first**", ""] + [f"- {line}" for line in ways_out(number)]
    out += ["", "**Start** (in the repository's folder; the first time `python native/bench/sitting.py rig`)", "", "```",
            f"python native/bench/sitting.py {number}", "```", "", "It names each step, says what to do with SW1 and flashes the board. `go` starts "
            "the step, `s` leaves it out for now, `q` ends the sitting.", "", "| Step | Min | What happens | You should see | If not |",
            "|---|---|---|---|---|"]
    for s in about.steps:
        only = " (only if the program asks for it)" if s.needed is capped else ""
        hands = f"**{s.hands}.** " if s.hands else ""
        out.append(f"| {s.name} | {s.minutes} | {hands}{s.what}{only} | {s.see} | {s.otherwise} |")
    moving = [(s.name, a) for s in about.steps for a in [of_the_page(s.name)] if a.claw is not None]
    if moving:
        out += ["", "**What moves, how far and how fast**", "", f"{announce.STAND} {announce.UNDER} The numbers are the claw's; the programs say them again "
                "before they start.", ""]
        same = {}
        for name, a in moving:
            same.setdefault((a.what, str(a.claw)), []).append(name)
        out += [f"- **{', '.join(names)}**: {what} {claw[0].upper()}{claw[1:]}." for (what, claw), names in same.items()]
    if number == 3:
        out += ["", YOURS, "", "**What waits for the update package (B10), and is left out today**", ""] + [f"- {line}" for line in WAITS_FOR_B10]
    out += ["", "**At the end**: lay the arm down, 12 V off, every plug out. Then `python native/bench/proposed_values.py --arm-serial "
            "V1-0001`, and send its list and the folder `native/bench/records` to the build session. Was a servo, a cable, the supply or a printed part changed "
            "since the last sitting: `python native/bench/sitting.py changed` first.", "",
            "<details><summary>The same commands by hand (your own ports and arm; add --supply, --pc-model, --os-build, --cpu, --ram-gb, --power)"
            "</summary>", "", "```"]
    last = None
    for s in about.steps:
        if s.image and s.image != last:
            out.append(f"python native/bench/flash_image.py {s.image} --port COM5")
            last = s.image
        if s.needed is capped:
            out.append("# only if the program asked for it:")
        if s.sw1 == USB:
            last = None
        argv = s.command(BY_HAND, s.left([], BY_HAND))
        out.append(printable(argv if "--arm-serial" in argv else [*argv, "--arm-serial", "V1-0001"]))
    return "\n".join(out + ["```", "", "</details>", ""])


class Runner:
    """``start(argv) -> exit code`` runs one program; ``board()`` asks the board what it runs: its HELLO_ACK, None without an answer."""

    def __init__(self, number, rig, *, ask=keyboard.ask, say=print, start=None, board=None):
        self.number, self.rig, self.ask, self.say = number, rig, ask, say
        self.steps = SITTINGS[number].steps
        self.start = start or self._start
        self.board = board or self._board
        self.sw1 = None               # nobody knows where it stands until it is asked for
        self.on_chip = None           # (image, its hash) that flash_image.py read back or wrote in this sitting
        self.hands = None             # the last work with plugs he was asked for
        self.skipped = set()

    def _start(self, argv):
        proc = subprocess.Popen([sys.executable, os.path.join(BENCH, argv[0]), *argv[1:]])
        while True:
            try:
                return proc.wait()
            except KeyboardInterrupt:     # it is the program's: it ends itself, and this waits for it
                continue

    def _board(self):
        from lib import hat_link  # noqa: PLC0415
        return flash_image.asked(lambda: hat_link.open_port(self.rig["board_port"], timeout=0.05), 3.0)

    def docs(self):
        return records.load(self.rig.get("records_dir"))

    def next(self, docs):
        for step in self.steps:
            if step.name not in self.skipped and state_of(step, docs, self.rig)[0] == "next":
                return step
        return None

    def ready(self, step):
        """The plugs, the switch and the image as the step needs them; False when they are not."""
        if step.hands and step.hands != self.hands:
            self.ask(f"{step.hands}. Press Enter when that is done ")
            self.hands = step.hands
        if step.sw1 is not None and self.sw1 != step.sw1:
            keyboard.go(self.ask, f"Lies the arm limp? Then SW1 to the {step.sw1}. Type {SW1_WORD[step.sw1]} and Enter when it stands there ")
            self.sw1 = step.sw1
        if step.image is None or step.sw1 != ESP32:
            return True
        about = {"fw_version": self.rig["versions"].get(step.image), "commit": self.rig.get("commits", {}).get(step.image, "")}
        if about["fw_version"] is None:
            self.say(f"The image „{step.image}“ is not in native/bench/images: build it first (images.sh). This step waits.")
            return False
        build = (step.image, self.rig["hashes"].get(step.image, ""))
        ack = self.board()
        if self.on_chip != build or ack is None or flash_image.other_build(ack, about):
            new = ack is None and keyboard.yes(self.ask, "The board does not answer. Is this HAT new from the shop, never flashed by us? (y/n) ")
            keyboard.go(self.ask, f"The board needs the image {step.image} for this; what is on it already is read back, not written again (a minute at most). Lies the "
                        "arm limp? Type flash and Enter ")
            code = self.start(["flash_image.py", step.image, "--port", self.rig["board_port"], *(["--erase"] if new else [])])
            ack = self.board()
            if code != 0 or ack is None or flash_image.other_build(ack, about):
                self.on_chip = None
                self.say(f"The board does not run {step.image}. Read the words above, then start the sitting again.")
                return False
            self.on_chip = build
        return True

    def put_back_first(self):
        """A trial that is open when a sitting begins is one of another day, or of a sitting that broke off, and one that is open
        when its own steps are over was not put back: nobody knows what the servos carry. It is put back before anything else."""
        name = open_trial(self.rig)
        back = every_step().get({"acc85": "trial-85-back", "p16": "trial-p16-back"}.get(name))
        while back is not None and open_trial(self.rig) is not None:
            self.say(f"The servos may still carry the trial value „{name}“ from before: it is put back first.")
            self.ready(back)
            self.start(command_of(back, self.rig, []))
            if open_trial(self.rig) is not None:
                self.ask("The trial is still open. Read the words above, put right what they name, then press Enter ")

    def leave_out(self, step):
        """For this sitting. A trial's run that is left out takes its „set" with it, or that one would come again and again."""
        self.skipped |= {step.name, step.name.replace("-run", "-set")}

    def run(self):
        """Step after step until everything is done, or the operator stops. 0 when nothing is left."""
        for folder in record.adopt_open(self.rig.get("records_dir")):
            self.say(f"An earlier run ended without a word; its record up to then: {folder}")
        self.say("BEFORE ANYTHING ELSE:\n" + "\n".join(f"  - {line.replace('**', '')}" for line in ways_out(self.number)))
        self.put_back_first()
        docs = self.docs()                # read again only when a program ran: every raw file of every record is checked in it
        while True:
            for line in overview(self.number, docs, self.rig):
                self.say(line)
            step = self.next(docs)
            if step is not None and open_trial(self.rig) is not None and not step.name.startswith("trial-"):
                self.put_back_first()     # his „put back" was left out or failed: every other program would refuse
                docs = self.docs()
                continue
            if step is None:
                left = [s.name for s in self.steps if state_of(s, docs, self.rig)[0] in ("next", "waits")]
                self.say("This sitting is complete. Lay the arm down, 12 V off." if not left else
                         f"What is left was skipped or waits for it: {', '.join(left)}. Lay the arm down, 12 V off.")
                return 1 if left else 0
            left = step.left(docs, self.rig)
            argv = command_of(step, self.rig, left)
            self.say(f"\nNEXT: {step.name}, about {step.minutes} min: {step.what}.\n  You should see: {step.see}.\n  If not: {step.otherwise}.\n"
                     f"  {announcement_of(step, self.rig, left).what}\n  {printable(argv)}")
            said = keyboard.choose(self.ask, "go starts it, s leaves it out for now, q ends the sitting: ", ("go", "s", "q"))
            if said == "q":
                self.say("The sitting stops here. Lay the arm down, 12 V off. Start it again any day: what is recorded is not asked again.")
                return 1
            if said == "s" or not self.ready(step):
                self.leave_out(step)
                continue
            code = self.start(argv)
            if step.name == "checklist-limp":
                self.on_chip = None       # its item „diag-unsigned" flashes the board itself
            docs = self.docs()
            still = step.left(docs, self.rig)
            if not still:
                self.say(f"{step.name}: recorded.")
                continue
            self.say(f"{step.name} is not complete (exit code {code}); left: {', '.join(still)}.\n  {step.otherwise}.")
            if keyboard.choose(self.ask, "next goes on with the next step it does not hold back, r runs this one again: ", ("next", "r")) == "next":
                self.leave_out(step)


def note_change(ask, rig, script=__file__):
    """The operator's word that the arm is another one: a record, and everything measured before it is „older“ (``records.changes``)."""
    what = ask("What was changed (e.g. servo 3 replaced; a new supply)? What was measured before counts no more. Ctrl+C: nothing was changed. ").strip()
    while not what:
        what = ask("In a few words, please: ").strip()
    about = argparse.Namespace(**{key: rig.get(key, "") for key in ("arm_serial", "supply", "pc_model", "os_build", "cpu", "ram_gb", "power")})
    return record.write_record(records.CHANGED, script, started_at=record.utc_now(), rig=record.rig(about), firmware=None, parameters={}, summary={"what": what},
                               proposed_bar={}, verdict="no_bar", records_dir=rig.get("records_dir"))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("what", choices=["rig", "changed", *(str(n) for n in SITTINGS)], help="rig, changed, or the sitting's number")
    ap.add_argument("--list", action="store_true", help="only say what is done and what is left")
    ap.add_argument("--page", action="store_true", help="print the sitting's page")
    ap.add_argument("--records-dir", default=None)
    ap.add_argument("--rig", default=RIG, help=argparse.SUPPRESS)
    args = ap.parse_args(argv)
    if args.page and args.what.isdigit():
        print(page(int(args.what)), end="")
        return 0
    if args.what == "rig":
        ask_rig(keyboard.ask, args.rig)
        return 0
    rig = load_rig(args.rig)
    if rig is None:
        raise SystemExit("The rig is not known yet: python native/bench/sitting.py rig")
    rig = with_images(rig)
    if args.records_dir:
        rig["records_dir"] = args.records_dir
    if args.what == "changed":
        print(f"noted: {note_change(keyboard.ask, rig)}")
        return 0
    number = int(args.what)
    if args.list:
        print("\n".join(overview(number, records.load(rig.get("records_dir")), rig)))
        return 0
    try:
        return Runner(number, rig).run()
    except (KeyboardInterrupt, EOFError):
        print("\nThe sitting stops here. What is recorded is not asked again.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
