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
import b6_collision as b6  # noqa: E402
import b6_fit  # noqa: E402
import b10_seam as b10  # noqa: E402
import b12_teleop_lag_v1 as b12  # noqa: E402
import b13_windows_soak as b13  # noqa: E402
import flash_image  # noqa: E402
import hil_checklist as hil  # noqa: E402
import p7_ota_power_cut as p7  # noqa: E402
import rg_h1_hold_home as rg  # noqa: E402
import shoulder_load  # noqa: E402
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
from lib import announce, before, hat_arm, hat_bars, keyboard, payload, record, records, trial, trips  # noqa: E402
from lib.before import ARM, ESP32, USB  # noqa: E402

RIG = os.path.join(BENCH, "rig.json")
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
                   ("leader_port", "The COM port of the leader's own adapter, or Enter while there is no leader"),
                   ("authority_key", "The provisioning key on its medium (the file's path; only the path is kept), or Enter while it is not here"))


class Step(NamedTuple):
    name: str                        # one word, printed and used by --only
    what: str                        # what happens, for the page and the screen
    minutes: int
    before: dict                     # what his hands do before it: {thing: state} (``lib/before.py``); a thing that is not named does not matter
    image: str | None                # what the board runs (None: no matter)
    command: Callable                # (rig, cases left) -> the program and its own arguments
    left: Callable                   # (docs, rig) -> what is not recorded yet: a list, empty when the step is done
    see: str                         # what he sees when it is right
    otherwise: str                   # what to do when it is not; printed before the step starts, too
    holds_back: tuple = ()           # the steps that must be done before this one, of any sitting
    needed: Callable = lambda docs, rig: None     # None, or why this arm does not need it
    reflashes: bool = False          # its program puts other images on the board: what is on it is read back before the next step
    waits: Callable = lambda docs, rig: None      # None, or what it waits for beside other steps: something the build session does
    failed: str = ""                 # where ``otherwise`` is an alarm for while it runs: what to do once its program has ended and something failed


class Sitting(NamedTuple):
    title: str
    about: str
    table: tuple                     # what lies on the table
    steps: list


POWERED = {"usb": "both", "servo": ARM, "power": "on"}
BY_HAND_USB, BY_HAND_ESP32 = {**POWERED, "sw1": USB, "bed": "table"}, {**POWERED, "sw1": ESP32, "bed": "table"}        # his hands move the limp arm
FREE = {**POWERED, "bed": "cushion", "bag": 0, "near": "nothing"}                                                      # the arm moves by itself
FREE_USB, FREE_ESP32 = {**FREE, "sw1": USB}, {**FREE, "sw1": ESP32}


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


def bears(*paths_of):
    """``needed`` of a step that stretches the arm out: may this arm's shoulder do it (``shoulder_load.refusal``)? ``paths_of``: each gives the
    paths of its cases, and the grams at the claw. An arm whose shoulder was not asked waits for ``shoulder``."""
    def needed(docs, rig):
        found = shoulder_load.newest(docs, rig["arm_serial"])
        for cases_of in paths_of if found else ():
            cases, grams = cases_of()
            why = shoulder_load.refusal(found, cases, grams)
            if why:
                return f"gravity asks {found.times:.2f} times the drawing's torque of this arm's shoulder: {why}. Tell the build session"
        return None
    return needed


@functools.lru_cache(maxsize=None)
def in_motion(module):
    """What a program that moves asks of the shoulder, case by case; worked out once, when somebody asks."""
    return functools.lru_cache(lambda: ([shoulder_load.asked(module.moves_of(case)[1]) for case in module.CASES if module.moves_of(case)[1]], 0.0))


def standing(*poses, grams=0.0):
    """The same of poses it stands in."""
    return functools.lru_cache(lambda: ([shoulder_load.asked([[(list(pose), 0.0)]]) for pose in poses], grams))


LOOPS, FALLS = in_motion(x2), standing(*(pose for _name, pose in rg.FALL_STARTS if pose is not None))
bears_loops = bears(LOOPS)


def capped(docs, rig):
    """X1's second run at 254 is for an arm whose register 85 caps the first."""
    most = x1.maximum_of(docs, rig["arm_serial"])
    return bears(in_motion(x1))(docs, rig) or ("register 85 of this arm does not cap anything" if most is None or most >= 254 else None)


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


def holds(pose, grams):
    name = f"{pose}-{grams}g"

    def left(docs, rig):
        """[] when a hold passed whose loads fit the bag, else its name, with what the loads say."""
        whys = [shoulder_load.not_as_said(docs, rig["arm_serial"], d) for d in records.holds(docs, rig["arm_serial"], pose, float(grams))
                if d["verdict_by_script"] == "pass"]
        return [] if None in whys else [f"{name} ({whys[-1]})" if whys else name]
    return Step(name, f"holds {grams or 'nothing'}{' g' if grams else ''} at „{pose}“ for 2 minutes", 5, {**FREE_USB, "bag": grams}, None,
                on_servos("rg_h1_hold_home.py", "--part", "hold", "--hold-s", "120", "--pose", pose, "--payload-g", str(grams)), left,
                "a live line a second, no STOP RULE; then the glide home",
                "STOP RULE CROSSED: a hand under the forearm, 12 V off, Ctrl+C once. Then no heavier weight; go on with the next pose only "
                "if this was not HOME", needed=bears(standing(rg.HOLD_POSES[pose], grams=float(grams))),
                failed="The lines above say what was too much. No heavier weight today; go on with the next pose only if this was not HOME")


# The items of the checklist about the board's updates; a person does them beside the limp arm (``BESIDE_THE_LIMP_ARM``).
UPDATE_ITEMS = ("dfu-signature", "passthrough-idle", "prov-nonces")
LIMP_ITEMS = ("probe-while-booting", "boot-is-limp", "no-probe-ack", "diag-unsigned", "spare-servo")
# What must hold before the board moves the arm in anything else: each joint is the one it says, and every stop stops.
FIRST_ITEMS = ("one-joint-at-a-time", "torque-on-in-place", "limp-claw", *(i for i in hil.ITEMS if i.startswith(("stops-in-", "boot-key-"))),
               "teleop-without-rows", "rows-without-heartbeats")
OTHER_ITEMS = tuple(i for i in hil.ITEMS if i not in LIMP_ITEMS + FIRST_ITEMS + UPDATE_ITEMS)
WRITE_DOWN = "write down what you saw and go on: the record keeps the numbers"
LAY_IT_DOWN = "What failed stands above. If the arm still stands: a hand under its forearm, then the 12 V off. Call the build session"


def loose(model, what, minutes, words, program, own, gate, **more):
    serial = f"loose-STS{model}"
    return Step(f"loose-{model}-{what}", f"one loose STS{model} alone on the bus: {words}", minutes, {**POWERED, "servo": f"STS{model}", "sw1": USB}, None,
                lambda rig, left: [program, *own, "--bench", "--port", rig["servo_port"], "--arm-serial", serial],
                once(gate, arm=serial), "a record", "exactly one servo on the bus?", **more)


def chain(steps):
    """Each of them waits for the one before, the first for the two hours at HOME; and all of them for what the shoulder says."""
    out = []
    for step in steps:
        out.append(step._replace(holds_back=(out[-1].name if out else "two-hours", "shoulder")))
    return out


def x_step(name, module, image, minutes, what, **more):
    program = os.path.basename(module.__file__)
    return Step(name, what, minutes, more.pop("before", FREE_ESP32), image, on_board(program, option="--cases", every=module.CASES), cases(module.GATE, module.CASES, image), "ends with "
                "„verdict by script“ and a record", WRITE_DOWN, **more)


def with_leader(name, module, minutes, what, see, *own, **more):
    program = os.path.basename(module.__file__)
    return Step(name, what, minutes, {**FREE_ESP32, "usb": "board", "leader": "arm"}, "prod",
                lambda rig, left: [program, *own, "--bench", "--port", rig["board_port"], "--leader-port", rig.get("leader_port") or "auto"],
                lambda docs, rig: [] if any(records.whole(d) and (d["verdict_by_script"] != "no_bar" or module is b12 and d["summary"]["runs"] == b12.RUNS)
                                            for d in records.of(docs, module.GATE, rig["arm_serial"], **more)) else [module.GATE],
                see, WRITE_DOWN, holds_back=("limp", "checklist"))


def beside_the_limp_arm(name, what, minutes, image, command, left, see, otherwise, holds_back=("checklist-limp",), **more):
    """A step in which his hands are at the board (its plugs, its keys, other images) and the arm lies there and never moves."""
    return Step(name, what, minutes, BY_HAND_ESP32, image, command, left, see, otherwise, holds_back=holds_back, reflashes=True, **more)


LISTENS = {**FREE_ESP32, "near": "ear"}
PROD_IMAGE = os.path.join(flash_image.IMAGES, "prod", "edubotics_hat_a.bin")      # as the board runs it: unsigned


def cuts_left(docs, rig):
    """P7's cases, over every image that has the update of the one in the folder (``update_ground``)."""
    ground = rig.get("grounds", {}).get("p7")
    return records.left(records.of(docs, p7.GATE, rig["arm_serial"], older=True, update_ground=ground), p7.CASES) if ground else list(p7.CASES)


def no_key(docs, rig):
    return None if rig.get("authority_key") else "the provisioning key is not here: bring its medium, name it (sitting.py rig), and this step comes"


# The board's updates, at the end of sitting 1; the power cuts are a sitting of their own (6), for they take an hour and a half.
BESIDE_THE_LIMP_ARM = [
    beside_the_limp_arm(
        "updates", "the updates the board must refuse, and a thousand of its random numbers", 25, "prod",
        lambda rig, left: ["hil_checklist.py", "--image", PROD_IMAGE, "--bench", "--port", rig["board_port"], "--items", ",".join(left)],
        cases("HIL", ("dfu-signature", "prov-nonces"), "prod"), "every item ok", "STOP. Call the build session"),
    beside_the_limp_arm(
        "passthrough", "the way to the servos for a swap: opens for the owner's key alone; openssl asks for its passphrase, twice", 3, "prod",
        lambda rig, left: ["hil_checklist.py", "--authority-key", rig.get("authority_key") or "the key on its medium", "--bench", "--port",
                           rig["board_port"], "--items", ",".join(left)],
        cases("HIL", ("passthrough-idle",), "prod"), "every item ok", "answered bad_signature: is it the key of this image (native/KEYS.md)? Anything else: "
        "STOP, call the build session", needed=no_key),
]


# ── the collision stop ──────────────────────────────────────────────────────
def right_weights(docs, rig):
    """The evaluation is of no use before the masses in the stop's model are this arm's."""
    return b6_fit.not_taken_over(docs, rig["arm_serial"])


def on_the_board(docs, rig):
    """The newest evaluation that passed, when the images have its numbers: the model's record names what it took in. None: they have older ones, or none."""
    fits = [d for d in b6_fit.of_run(docs, rig["arm_serial"], "fit") if d["verdict_by_script"] == "pass"]
    return fits[-1] if fits and set((b6.spec.COLLISION_FIT_RECORD or "").split(",")) == set(fits[-1]["parameters"]["records"]) else None


def knows_the_arm(docs, rig):
    return None if on_the_board(docs, rig) else "for the build session: it puts the numbers of the newest evaluation into the board's images"


def what_ships(docs, rig):
    """X11 proves the numbers of an evaluation with the presses in it."""
    fit = on_the_board(docs, rig)
    return None if fit and fit["parameters"]["contact_records"] else "for the build session: it sets what ships, with the numbers of „evaluate-again“"


def weight_words():
    """What the owner signs with the stop: the heaviest object, and what it costs in force."""
    spec, now = b6.spec, b6.spec.COLLISION_PAYLOAD_G
    rows = [payload.line(g, [b6_fit.FLOOR + w for w in payload.load(g, spec.COLLISION_A)], spec.COLLISION_A) for g in b6_fit.WEIGHTS_G]
    return (f"**You sign a weight with it: the heaviest object the arm lifts, {now} g now.** The stop does not know what the claw carries. A weight reads as a push, so its threshold has "
            "to be wide enough for it, and then a hand has to press harder, too. By the design numbers („evaluate“ prints the same lines with this arm's own):\n\n"
            + "\n".join(f"- {row}" for row in rows)
            + "\n\nWhere the servos do not hold a weight for good, joint 2 protects itself after a while and gives way: the arm sinks there, and the stop ends the teleoperation. "
              "With more than the weight you sign the arm may stop although nothing touched it. To choose another weight, tell the build session: it is one number, then „evaluate“ again.")


def evaluated(*runs):
    """The newest evaluation that did not fail took in every B6 record of ``runs``, of each there is one, and every half hour with a false trip (X11's: the evaluation
    that takes half hours at all): new numbers have to clear its cycles. And it looked at the maps of every other arm."""
    def left(docs, rig):
        fits = [d for d in b6_fit.of_run(docs, rig["arm_serial"], "fit") if d["verdict_by_script"] == "pass"]
        seen = set() if not fits else set(fits[-1]["parameters"]["records"]) | set(fits[-1]["parameters"]["contact_records"])
        mine = {run: [d for d in b6_fit.of_run(docs, rig["arm_serial"], run) if not b6_fit.was_touched(d)] for run in (*runs, "soak")}
        found = [[d["record_id"] for d in mine[run] if d["gate"] == "B6"] for run in runs]
        tripped = [d["record_id"] for d in mine["soak"] if d["summary"].get("false_trips") and d["gate"] == ("X11" if "soak" in runs else "B6")]
        theirs = {d["record_id"] for serial in b6_fit.other_arms(docs, rig["arm_serial"]) for d in b6_fit.of_run(docs, serial, "maps")}
        compared = bool(fits) and theirs.issubset(fits[-1]["parameters"]["other_maps"])
        return [] if compared and all(found) and seen.issuperset(sum(found, tripped)) else ["the evaluation"]
    return left


def maps(speed):
    """The load maps at one speed. Another build of the firmware does not make them older: they are true of the arm."""
    mine = [case for case in b6.CASES if case.startswith(f"{speed}:")]
    return Step(f"load-maps-{speed}", f"{sum(map(len, b6.BLOCKS))} poses at {speed} rad/s, a second in each", b6.minutes_of(mine) + 2, FREE_ESP32, "bench-50",
                on_board("b6_collision.py", "maps", option="--cases"), cases("B6", mine, run="maps"), "every block ok", "„its servo protects itself“: a hand under the "
                "forearm, the 12 V off; call the build session", holds_back=("checklist", "shoulder"), needed=bears(in_motion(b6)), failed=LAY_IT_DOWN)


def evaluation(name, what, holds_back, *runs):
    return Step(name, what, 5, {}, None, lambda rig, left: ["b6_fit.py"], evaluated(*runs), "a line for each joint, and at the end a block for arm_spec.py", "send the record to the build "
                "session", holds_back=holds_back, waits=right_weights)


def stop_step(gate, name, what, minutes, run, *own, see, **more):
    """A test of the stop itself. B6's are what the numbers that ship are reckoned from, on whatever numbers they ran; X11's prove these and no others."""
    waits = what_ships if gate == "X11" else knows_the_arm
    image = "prod" if gate == "X11" else "bench-50"           # the bench image records every servo's current, too
    if run in b6.STREAMED:
        before = {"contact": FREE_ESP32, "touch": {**FREE_ESP32, "near": "gauge"}, "lift": {**FREE_ESP32, "bag": b6.LIFT["grams"]}}[run]
        def left(docs, rig):
            these = {"stop_numbers": b6.STOP_NUMBERS, "grams": b6.LIFT["grams"]} if run == "lift" else {}
            return cases(gate, b6.EVERY[run], "prod" if gate == "X11" else None, run=run, **these)(docs, rig)
        return Step(name, what, minutes, before, image,
                    on_board("b6_collision.py", run, "--gate", gate, *own, option="--cases", every=b6.EVERY[run]), left, see, WRITE_DOWN, waits=waits, **more)

    def tripped(docs, rig):
        """Every half hour with these numbers counts: tried until it passes, no false trip would be a bar."""
        found = [d["record_id"] for d in records.of(docs, trips.GATE, rig["arm_serial"], run=run, stop_numbers=b6.STOP_NUMBERS, **{"in": gate}) if trips.false(d)]
        return f"for the build session: a false trip with these numbers ({', '.join(found)}), and no further half hour makes them right" if found else None

    def left(docs, rig):
        """B6's quiet half hour from which these numbers were reckoned has done its work: X11's proves them."""
        wrong, named = tripped(docs, rig), (b6.spec.COLLISION_FIT_RECORD or "").split(",")
        if wrong:
            return [wrong]
        if gate == "B6" and any(d["verdict_by_script"] == "pass" and d["record_id"] in named for d in records.of(docs, gate, rig["arm_serial"], run="soak")):
            return []
        return once(gate, complete=True, image="prod" if gate == "X11" else None, run="soak", stop_numbers=b6.STOP_NUMBERS)(docs, rig)
    return with_leader(name, b6, minutes, what, see, "soak", "--gate", gate, *own)._replace(left=left, waits=lambda docs, rig: waits(docs, rig) or tripped(docs, rig), image=image, **more)


SITTINGS = {
    1: Sitting("The limp arm", "Nothing moves by itself today. You learn whether this arm is built as drawn and whether the board hears its servos.", (
        "the arm, lying down, its jig, and a cushion", "a kitchen or parcel scale (1 g), a caliper, a protractor",
        "one loose STS3215 and one loose STS3250, new from the shop, with their cables",
        "the HAT, to be compared once with what these pages say: beside its two USB sockets do you read „Bus Servo“, next to the yellow plug, and „ESP32-USB“, at the "
        "outer one? And „ESP32“ and „USB“ at the two ends of the slide switch? If not: stop, and tell the build session what you read"), [
        Step("weigh", "the arm on the scale, no cable, no power", 20, {"power": "off", "usb": "out", "bed": "scale"}, None,
             lambda rig, left: ["vr_checks.py", "--manual", "C0"], once("C0"), "a weight between 600 and 2000 g", "the scale is on grams? Type it as it is: it "
             "corrects the drawing and decides nothing today"),
        Step("order", "you turn each limp joint by hand, no key: which servo moved, which way", 8, BY_HAND_USB, None,
             on_servos("vr_checks.py", "--gate", "VR1", "--gate", "VR3"), both(once("VR1"), once("VR3")), "VR1 pass, VR3 pass",
             "„always turned together“: the same step once more. Anything else: STOP. Do not energise this arm. Call the build session"),
        Step("windows", "what provisioning would write, and what is in the servos", 5, {**BY_HAND_USB, "bed": "jig"}, None,
             on_servos("vr_checks.py", "--gate", "VR4"), once("VR4"), "a record without „stopped_by“", "STOP. Call the build session"),
        Step("registers", "reads every register of the six servos, and the board's chip", 3, BY_HAND_USB, None,
             lambda rig, left: ["b9_register_dump.py", "--servos", "arm", "--hat-port", rig["board_port"], "--bench", "--port", rig["servo_port"]],
             once("B9", servos="arm"), "6 servo(s) dumped", "the board's port in the rig right (sitting.py rig)?"),
        Step("measures", "caliper at joint 1's axis, protractor at the open claw", 8, BY_HAND_USB, None,
             on_servos("vr_checks.py", "--gate", "VR9", "--gate", "VR16"), both(once("VR9"), once("VR16")), "VR9 pass, VR16 pass", WRITE_DOWN),
        *[step for model in ("3215", "3250") for step in (
            loose(model, "registers", 5, "its registers as the shop sends it", "b9_register_dump.py", ("--servos", "loose"), "B9"),
            loose(model, "goal", 4, "does a goal write switch it on by itself", "b7_goal_write_autotorque.py", (), "B7"),
            *([loose(model, "number", 2, "it gets the number 6, for the checklist's „spare servo“", "spare_number.py", (), "SPARE-NUMBER",
                     holds_back=("loose-3215-registers", "loose-3215-goal"))] if model == "3215" else []))],
        Step("echo", "10 000 echoes over the USB cable", 3, BY_HAND_ESP32, "diag", on_board("s13c_echo_latency.py", bench=False), once("S13c", image="diag"),
             "none lost, p99 under 5 ms", "another USB cable, no hub; once more; then " + WRITE_DOWN),
        Step("ports", "2 000 times open and close: does the board restart", 20, BY_HAND_ESP32, "diag", on_board("b3_port_open_reset.py", bench=False),
             once("B3", image="diag"), "0 resets in „deasserted“", WRITE_DOWN),
        Step("bus", "the servo bus's timing; the second half you move the limp arm by hand", 20, BY_HAND_ESP32, "diag",
             on_board("b1_bus_timing.py", bench=False), once("B1", image="diag"), "missed 0, corrupt 0 or 1", "missed replies: every servo cable seated? once more; then "
             "STOP: the arm must not move on a bus that loses replies"),
        beside_the_limp_arm("checklist-limp", "the checklist's first items, the arm limp", 25, "prod", on_board("hil_checklist.py", option="--items"),
             cases("HIL", LIMP_ITEMS, "prod"), "every item ok", "a servo that is stiff on a limp board: 12 V off, call the build session",
             holds_back=("loose-3215-number",), failed="What failed stands above. The 12 V off, and call the build session"),
        *BESIDE_THE_LIMP_ARM,
    ]),
    2: Sitting("The arm moves for the first time", "Today's driver, not the board, energises the arm, holds HOME for two hours and lets it fall three times.", (
        f"the arm clamped to the table, a flat cushion where it falls (at most {announce.CUSHION_CM} cm), the camera tower taken off, {announce.FREE_CM} cm free all "
        "round", "a phone on a stand that films at 60 pictures a second",
        "a clock; something to read: you stay beside the arm for the two hours"), [
        Step("pull-in", "you lay it twice; each time it comes under power and glides to HOME", 15, FREE_USB, None, on_servos("pull_in_check.py"),
             once("PULL-IN", any_verdict=True), "two glides to HOME", "a joint more than 4 ticks outside its window: write it down; no hold today "
             "if the glide was refused twice", holds_back=("order", "windows")),
        Step("shoulder", "it goes to „stretched“, nods there and feels its own weight: that decides which of the later steps this arm does", 4, FREE_USB, None,
             on_servos("shoulder_load.py"), once("SHOULDER"), "a line „the shoulder: …“ with times_the_drawing between 0.7 and 1.5", "„not measured“: run it again. Twice: "
             "call the build session, no step that stretches the arm out runs without it", holds_back=("pull-in",)),
        Step("two-hours", "two hours at HOME under your eyes, then three falls", 165, {**FREE_USB, "film": "ready"}, None,
             lambda rig, left: ["rg_h1_hold_home.py", *(["--part", "hold"] if left == ["hold only"] else []), "--bench", "--port",
                                rig["servo_port"]],
             lambda docs, rig: [] if any(d["verdict_by_script"] == "pass" for d in records.holds(docs, rig["arm_serial"], "home", 0.0)
                                         if d["parameters"]["hold_s"] >= 7200) else
             (["hold only"] if bears(FALLS)(docs, rig) else ["hold and falls"]),
             "a live line a second for two hours", "STOP RULE CROSSED: a hand under the forearm, 12 V off, Ctrl+C once, wait for „record:“. The "
             "sitting ends there; call the build session", holds_back=("shoulder",), failed=LAY_IT_DOWN),
    ]),
    3: Sitting("The board moves the arm", "The checklist first: every stop must stop. Then short motions that show how the servos really move.", (
        f"the arm clamped to the table, a flat cushion where it falls (at most {announce.CUSHION_CM} cm), the camera tower taken off, {announce.FREE_CM} cm free all "
        "round",
        "a padded block that joints 2 and 3 can run into", "a meter in the 12 V line that shows amperes, and an infrared thermometer",
        "a hand under the forearm whenever the program asks for it", "no glue: SW1 still moves today"), [
        Step("stress", "ten minutes of hard motion; watch the meter and the plug", 15, {**FREE_USB, "meter": "in"}, None, on_servos("b2_power.py", "--profile", "stress"),
             once("B2b", complete=True), "no reset, 10.8 V at least", "a reset: the supply or its cable. STOP, call the build session",
             holds_back=("pull-in",), failed=LAY_IT_DOWN),
        *[Step(f"blocked-{j}", f"joint {j} runs slowly into a padded block", 6, {**FREE_USB, "near": "block"}, None,
               on_servos("b2_power.py", "--profile", "blocked", "--joint", str(j)), once("B2c", joint=j), "the joint stops at the pad, no other servo "
               "resets", "not blocked: the pad must stand within 23 degrees; once more", holds_back=("stress",)) for j in (2, 3)],
        Step("checklist", "the checklist with the arm standing: each joint, and every stop", 22, FREE_ESP32, "prod",
             on_board("hil_checklist.py", option="--items"), cases("HIL", FIRST_ITEMS, "prod"), "every item ok", "one joint moves another's way, "
             "or a stop does not stop: STOP, 12 V off, call the build session", holds_back=("pull-in", "bus", "checklist-limp"), failed=LAY_IT_DOWN),
        Step("checklist-rest", "its other items: SW1, a cable, the 12 V, the two times five minutes", 24, FREE_ESP32, "prod",
             lambda rig, left: ["hil_checklist.py", "--servo-port", rig["servo_port"], "--bench", "--port", rig["board_port"], "--items",
                                ",".join(left)],
             cases("HIL", OTHER_ITEMS, "prod"), "every item ok", WRITE_DOWN, holds_back=("checklist",)),
        Step("link-loss", "the computer goes away while the arm moves, and 21 times the arm must stop by itself; you pull the cable twice. 21, because a board may be late "
             "only now and then: one that is late one time in five gets through once in 100, one that is late one time in ten about once in nine", 8, FREE_ESP32, "prod",
             on_board("b4_link_loss.py", option="--cases", every=b4.CASES), cases("B4", b4.CASES, "prod"), "every stop 1.0 s after the last word; after a "
             "pause of less than a second it goes on", "it still moves 10 s after its program or its cable is gone, or it comes at you: the 12 V plug at once, let it fall. STOP",
             holds_back=("checklist",), failed=LAY_IT_DOWN),
        Step("stalls", "the computer stalls", 4, FREE_ESP32, "prod", on_board("b5_stall_smoothness.py"),
             lambda docs, rig: [] if not cases("B5", b5.CASES, "prod")(docs, rig) else ["all"], "every case ok", WRITE_DOWN,
             holds_back=("checklist",), failed=WRITE_DOWN),
        Step("edge", "joints 2 and 3 at the end of their map; the last run is at full speed", 5, FREE_ESP32, "prod",
             on_board("b10_seam.py", option="--cases", every=b10.CASES), cases("B10", b10.CASES, "prod"), "refused at the stop, under 128 ticks of overshoot",
             "„past the end of its map“: write the degrees down, never energise it there", holds_back=("checklist", "shoulder"), needed=bears(in_motion(b10))),
        Step("wrist", "joint 4 at 110 degrees either way: does anything touch", 3, FREE_ESP32, "prod", on_board("vr11_joint4.py"),
             lambda docs, rig: [] if not cases("VR11", vr11.CASES, "prod")(docs, rig) else ["both"], "nothing touches", WRITE_DOWN,
             holds_back=("checklist", "shoulder"), needed=bears(in_motion(vr11))),
        x_step("planner-50", x1, "bench-50", 6, "every joint alone: ramps and jumps", holds_back=("checklist", "shoulder"), needed=bears(in_motion(x1))),
        x_step("dead-zone", x10, "bench-50", 6, "steps of one to five ticks: you see nothing move", holds_back=("checklist", "shoulder"),
               needed=bears(in_motion(x10))),
        x_step("planner-150", x1, "bench-150", 6, "the same ramps and jumps", holds_back=("planner-50", "shoulder"), needed=bears(in_motion(x1))),
        x_step("planner-0", x1, "bench-0", 6, "the same, as hard as the servos can", holds_back=("planner-150", "shoulder"), needed=bears(in_motion(x1))),
        Step("planner-254", "the same, as hard as it may ship", 6, FREE_ESP32, "bench-254", on_board("x1_planner.py", option="--cases", every=x1.CASES),
             cases("X1", x1.CASES, "bench-254", trial=None), "at the end „planner: vc“ or „planner: none“", "„can not tell“: go on; the build session "
             "reads the raw data", holds_back=("planner-150",), needed=bears(in_motion(x1))),
        Step("trial-85-set", "raises the servos' own acceleration limit for a trial", 3, FREE_USB, None,
             lambda rig, left: ["trial_registers.py", "set", "acc85", "--bench", "--port", rig["servo_port"]],
             lambda docs, rig: [] if not trial_85_left(docs, rig) or open_trial(rig) == "acc85" else ["set"], "„LEAVE THE 12 V ON“",
             "run it again", holds_back=("planner-254",), needed=capped),
        Step("trial-85-run", "the ramps with it", 6, FREE_ESP32, "bench-254", on_board("x1_planner.py", "--trial", "acc85", option="--cases", every=x1.CASES),
             lambda docs, rig: trial_85_left(docs, rig), "as before", WRITE_DOWN, holds_back=("trial-85-set",), needed=capped),
        Step("trial-85-back", "puts the old value back; you switch the 12 V off and on once", 4, FREE_USB, None,
             lambda rig, left: ["trial_registers.py", "restore", "--bench", "--port", rig["servo_port"]],
             lambda docs, rig: ["restore"] if open_trial(rig) == "acc85" else [], "„The trial is closed“", "run it again until it says so; nothing "
             "else starts before", needed=capped),
        x_step("loops", x2, "bench-254", 9, "every joint swings in three poses", holds_back=("planner-254",), needed=bears_loops)._replace(
            left=lambda docs, rig: x2.cases_left(docs, rig["arm_serial"])),
        x_step("stops-254", x5, "bench-254", 3, "stops from 1, 2 and 3 rad/s; how far the claw runs on is yours to decide", holds_back=("loops",), needed=bears(LOOPS, in_motion(x5))),
        x_step("jumps-254", x4, "bench-254", 4, "the stream jumps; listen for a knock", holds_back=("loops",), needed=bears(LOOPS, in_motion(x4))),
        x_step("stall-254", x6, "bench-254", 2, "the stream ends at full speed", holds_back=("loops",), needed=bears(LOOPS, in_motion(x6))),
        Step("trial-p16-set", "LeRobot's position gain for a trial", 3, FREE_USB, None,
             lambda rig, left: ["trial_registers.py", "set", "p16", "--bench", "--port", rig["servo_port"]],
             lambda docs, rig: [] if not trial_p16_left(docs, rig) or open_trial(rig) == "p16" else ["set"], "„LEAVE THE 12 V ON“", "run it again",
             holds_back=("loops",), needed=bears_loops),
        Step("trial-p16-run", "the swings with it", 9, FREE_ESP32, "bench-254", on_board("x2_inner_loop.py", "--trial", "p16", option="--cases", every=x2.CASES),
             lambda docs, rig: trial_p16_left(docs, rig), "softer than before; no bar", WRITE_DOWN, holds_back=("trial-p16-set",),
             needed=bears_loops),
        Step("trial-p16-back", "puts the old value back; you switch the 12 V off and on once", 4, FREE_USB, None,
             lambda rig, left: ["trial_registers.py", "restore", "--bench", "--port", rig["servo_port"]],
             lambda docs, rig: ["restore"] if open_trial(rig) == "p16" else [], "„The trial is closed“", "run it again until it says so; nothing "
             "else starts before", needed=bears_loops),
        x_step("stops-254t", x5, "bench-254t", 3, "the tracker brakes; the same question", holds_back=("loops",), needed=bears(LOOPS, in_motion(x5))),
        x_step("jumps-254t", x4, "bench-254t", 4, "the stream jumps; listen for a knock", holds_back=("loops",), needed=bears(LOOPS, in_motion(x4))),
        x_step("stall-254t", x6, "bench-254t", 2, "the stream ends at full speed", holds_back=("loops",), needed=bears(LOOPS, in_motion(x6))),
        x_step("cycle-254t", x9, "bench-254t", 2, "how long the board's cycle takes", holds_back=("checklist",)),
    ]),
    4: Sitting("Load, force, noise and heat", "How much the arm carries, how hard the claw presses, how loud and how warm it gets.", (
        "bags of 20, 50 and 100 g, weighed, and tape", "the force gauge in a vise in front of the claw",
        "a sound meter (or a phone with a sound meter app) on a stand", f"the arm clamped to the table, the flat cushion, the tower off, {announce.FREE_CM} cm free all round",
        "a quiet room for the two half hours", "glue for SW1: after this sitting, and not before, it is fixed in the ESP32 position"), [
        *chain([holds("home", g) for g in (0, 20, 50, 100)]),
        *chain([holds("stretched", g) for g in (0, 20, 50, 100)]),
        *chain([holds("far", g) for g in (0, 20, 50)]),
        Step("pinch", "the claw presses the force gauge in its vise", 20, {**FREE_USB, "near": "gauge"}, None,
             lambda rig, left: ["pf1_pinch_force.py", "--point", "claw", "--gauge", rig.get("gauge") or "unknown", "--bench", "--port",
                                rig["servo_port"]],
             lambda docs, rig: [] if any(d["summary"].get("point") == "claw" and d["summary"].get("fit") for d in
                                         records.of(docs, "PF-1", rig["arm_serial"])) else ["claw"],
             "a force at two levels at least", "STOP RULE: 12 V off; " + WRITE_DOWN, holds_back=("pull-in",), failed=WRITE_DOWN),
        x_step("noise-50", x8, "bench-50", 33, "half an hour of motion; type the sound level when asked", holds_back=("checklist",),
               before=LISTENS)._replace(
            command=on_board("x8_noise_heat.py"), left=lambda docs, rig: [] if not cases("X8", x8.CASES, "bench-50")(docs, rig) else ["all"]),
        x_step("noise-254", x8, "bench-254", 33, "the same half hour, the sound meter at the same place", holds_back=("noise-50",), before=LISTENS)._replace(
            command=on_board("x8_noise_heat.py"), left=lambda docs, rig: [] if not cases("X8", x8.CASES, "bench-254")(docs, rig) else ["all"]),
        Step("warm-restart", "the five minutes across a restart, now that the board is warm", 7, FREE_ESP32, "prod",
             on_board("hil_checklist.py", "--items", RESTART), warm_left, "the arm falls after 5 minutes to 5 minutes 16",
             "it falls before 5 minutes: write the second down", holds_back=("checklist-rest",), needed=has_reboot),
    ]),
    5: Sitting("With the leader arm", "Waits until the leader is built (README, section 16). Everything runs on the slowest Windows 11 laptop there is.", (
        "the follower clamped to the table, the camera tower taken off", "the leader beside it, built, its ids and limits written (README, section 16)",
        "the laptop on its mains cable, no other program open"), [
        Step("leader-sample", "one loose leader servo (ST3215-C001) alone on the leader's adapter: its registers", 3, {"leader": "sample"}, None,
             lambda rig, left: ["b9_register_dump.py", "--servos", "loose", "--bench", "--port", rig.get("leader_port") or "COM?", "--arm-serial",
                                "C001-sample"],
             once("B9", arm="C001-sample"), "a record", "exactly one servo, 6 V?"),
        Step("limp", "is the leader limp also when its torque is on: you move each joint twice", 20, {"leader": "arm"}, None,
             lambda rig, left: ["leader_limp_check.py", "--bench", "--port", rig.get("leader_port") or "COM?"],
             lambda docs, rig: [] if any(d["verdict_by_script"] == "pass" and len(d["summary"].get("servos", ())) == 6 for d in docs
                                         if d["gate"] == "LEADER-LIMP") else ["LEADER-LIMP"],
             "no joint resists", "a joint resists: STOP, the leader's supply off, call the build session",
             failed="What failed stands above. The leader's supply off, and call the build session"),
        with_leader("evenness-timer", x12, 14, "one minute on the table, half a minute in the hand, ten minutes of slow motion", "pass, or numbers",
                    "--relay-tick", "timer", relay_tick="timer"),
        with_leader("evenness-state", x12, 14, "the same with the other clock", "pass, or numbers", "--relay-tick", "state", relay_tick="state"),
        with_leader("lag", b12, 5, "three times a minute of free teleoperation", "a lag per joint"),
        with_leader("parity", x3, 10, "you do ten things of 20 seconds; then the arm repeats them alone", "pass, or numbers"),
        with_leader("soak", b13, 122, "two hours, half of it teleoperation; this window minimised", "no port goes away"),
    ]),
    6: Sitting("The plug pulled in the middle of an update", "Any day after sitting 1; nothing waits for it but the release. The arm lies limp, or is not there: the HAT alone "
               "will do. Fifty times the board loses its power in an update, and it has to come back every time.", (
        "the HAT with ONE USB cable, in its ESP32 socket, where your hand reaches it: pulling it is the cut. The 12 V stays off all the while, and nothing goes into the "
        "HAT's servo socket: either would keep the board alive", "the arm, lying down, or no arm at all",
        "on the computer the whole folder `native/bench/images/p7`: an image of its own, for this sitting alone, and its updates beside it. This sitting is due again when "
        "the board's update itself was changed, or what it stands on, and not for every new firmware: the program knows it"), [
        beside_the_limp_arm(
            "power-cut", "50 updates, the USB cable pulled in the middle of each", 100, "p7", on_board("p7_ota_power_cut.py", option="--cases", every=p7.CASES), cuts_left,
            "after every cut the board answers", "„THE BOARD DOES NOT ANSWER“: nothing is lost for good, the chip can still be written over the same cable; but leave it as it "
            "is, it shows what went wrong. STOP, call the build session", holds_back=("checklist-limp", "updates"))
        ._replace(before={"usb": "board", "power": "off", "sw1": ESP32}),          # with the arm or without
    ]),
    7: Sitting("The collision stop", "The board learns how much each servo of this arm carries, so that it notices when the arm stands on something. In two halves, with the build session in "
               "between: first the load maps, for which the arm needs nobody but you; then, with new images, the stop itself. **What it does not do: while the arm is led, by the "
               "leader or by a program, it looks away, and only the servos' own torque limit holds the force down, about 12 N at the claw at HOME by the vendor's numbers, more nearer "
               "the base.** The step „touch“ measures that.\n\n" + weight_words() + "\n\n**What is done once and for all, and what may come again.** The load maps are true of "
               "this arm, whatever stop is reckoned from them: 54 minutes, once. They hold every servo's current as well now, so that a later stop which also judges a moving arm can "
               "be reckoned from the same maps. Press, touch, lift and the half hour are 71 minutes and test one way of stopping; so do the lift, the presses and the half hour with what ships, "
               "56 minutes more. If the build session ever changes how the stop decides, these come again and the maps do not. So plan two evenings, the maps on the first.\n\n**One arm is enough for this sitting, not for the schools.** Before the first school gets the "
               "stop a second arm goes through the load maps: sitting 8, best between the maps and „evaluate“ of this one.", (
        f"the arm clamped to the table, a flat cushion where it falls (at most {announce.CUSHION_CM} cm), the camera tower taken off, {announce.FREE_CM} cm free all round",
        "second half: a spring gauge that keeps its peak (0 to 50 N); for the step „touch“ PF-1's gauge in its vise, upright, on the padded block", "second half: the leader, as in sitting 5",
        f"second half: a bag of {b6.LIFT['grams']} g, by the kitchen scale, and tape"), [
        *[maps(speed) for speed in b6.SPEEDS_RAD_S],          # the slowest first: the arm has never been in these poses
        evaluation("evaluate", "nothing moves: this computer works the maps out", tuple(f"load-maps-{speed}" for speed in b6.SPEEDS_RAD_S), "maps"),
        stop_step("B6", "press", "nine times you press a spring gauge against the arm until it gives way", 15, "contact", see="under 15 N at the claw's tip",
                  holds_back=("evaluate", "checklist")),      # new images: first every stop stops, on them too
        stop_step("B6", "touch", "the claw itself comes down onto the gauge, at 0.1, then 0.3, then 1 rad/s: each only when the slower one stayed under 15 N", 15, "touch",
                  see="under 15 N each time; nobody's hand is near the gauge while the arm moves", holds_back=("press",)),
        stop_step("B6", "lift", f"the arm lifts a bag of {b6.LIFT['grams']} g to {len(b6.LIFT_CASES)} poses: the stop must not take it for a push", 5, "lift",
                  see="it does not trip", holds_back=("press",), needed=bears(functools.lru_cache(lambda: ([shoulder_load.asked(b6.lift_moves(c)[1]) for c in b6.LIFT_CASES],
                                                                                                            float(b6.LIFT["grams"]))))),
        stop_step("B6", "half-hour", "half an hour of teleoperation, and nothing may touch the arm", 36, "soak", see="no FALSE TRIP", holds_back=("press", "lift", "lag", "checklist")),
        evaluation("evaluate-again", "nothing moves: the maps once more, now with the presses and the half hour", ("half-hour",), "maps", "contact", "soak"),
        stop_step("X11", "press-shipping", "the same nine presses, once the build session has set what ships", 15, "contact", see="under 15 N at the claw's tip",
                  holds_back=("evaluate-again", "checklist")),
        stop_step("X11", "half-hour-shipping", "the same half hour, now with the arm judged after programs, too, once it stands", 36, "soak", "--program-scope", see="no FALSE TRIP",
                  holds_back=("press-shipping", "checklist")),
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
    """The rig, and what each image in the folder calls itself: ``versions``, ``hashes`` and ``commits`` by the image's name. All of them come
    from one commit, or what one measured would make what another did „older" (``records.builds``) and the sitting would go round and round."""
    out = dict(rig, versions={}, hashes={}, commits={}, grounds={})
    for name in ("diag", "prod", "bench-50", "bench-150", "bench-0", "bench-254", "bench-254t", "p7"):
        try:
            about = flash_image.manifest(name, images)
        except flash_image.Stop:
            continue
        out["versions"][name], out["hashes"][name] = about["fw_version"], about["app_sha256"]
        out["commits"][name] = about.get("commit", "").removesuffix("-dirty")
        out["grounds"][name] = about.get("update_ground")
    if len(set(out["commits"].values())) > 1:
        raise SystemExit(f"The images in {images} are of different builds: " + ", ".join(f"{name} of {commit[:8] or 'an unknown commit'}" for name, commit in
                         out["commits"].items()) + ". Build all of them from one commit: native/bench/images.sh, without a name")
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
    here = [("native/bench" + a[len(BENCH):]).replace(os.sep, "/") if a.startswith(BENCH + os.sep) else a for a in argv]
    return "python native/bench/" + " ".join(f'"{a}"' if " " in a or not a else a for a in here)


def every_step():
    return {step.name: step for sitting in SITTINGS.values() for step in sitting.steps}


SECOND_ARM = ("weigh", "order", "windows", "bus", "checklist-limp", "pull-in", "shoulder", "checklist", *(f"load-maps-{speed}" for speed in b6.SPEEDS_RAD_S), "evaluate")


def second(name):
    """The step once more, for an arm that needs only what its load maps rest on. What counts as done goes by the arm's serial number, as everywhere."""
    step = every_step()[name]
    return step._replace(name=f"{name}-2", holds_back=tuple(f"{before_it}-2" for before_it in step.holds_back if before_it in SECOND_ARM))


SITTINGS[8] = Sitting("A second arm", "**Before the first school gets the collision stop.** Every school's arm gets the same numbers, and they come from one arm. After a stop the board aims a "
                      "little above where the arm stands, because its servos give way under its weight. An arm that gives way less than the measured one climbs then, and pushes against "
                      "what is above it. So a second arm is weighed, checked and put through the same load maps, and nothing else of the other sittings. „evaluate“ says how far apart the "
                      "two are, and what ships takes the smaller number of the two: an arm that sinks a little is the harmless side.\n\n"
                      "First `python native/bench/sitting.py rig` with the second arm's serial number. The board may be the same one: its cable goes to this arm. Best before „evaluate“ of "
                      "sitting 7 on the first arm. If that was done already, sitting 7 asks for it again afterwards, and the lift, the presses and the half hour with what ships come again with the new numbers.", (
                          "the second arm, built and provisioned like the first, on the scale and then clamped to the table; the rest as in sittings 1, 2 and 3",),
                      [*map(second, SECOND_ARM[:-1]), second("evaluate")._replace(see="how far the claw of each arm would go with the other's numbers", otherwise="„is not compared“: it says why")])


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
    why = step.waits(docs, rig)
    return ("waits", why) if why else ("next", "")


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


PULL = "Pull the 12 V plug (or its switch) at once and let the arm fall when: a joint runs on after a stop, the arm comes at you, something smells or smokes, " \
       "a cable is caught, or a program says so. There is a cushion. Only when the arm stands still: first a hand under the forearm, then the plug."
WAITS = "A question that begins with „(The arm is under power“ waits 5 minutes. After that the arm has fallen by itself; answer all the same."
WORDS = "Before the arm moves, comes under power or is let go, the screen says what happens and names a word. Only that word starts it; an Enter alone, or a key " \
        "pressed too early, does nothing."
AGAIN = "„no verdict … Once more“ on the screen: in that motion the board heard nothing for too long. **The program makes the same motion again by itself, without a word from " \
        f"you**, {hat_arm.TRIES} times in all: stay where you stand. Then it says NOT MEASURED, which is no pass and no failure, and its last line says what helps."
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
    dark = all(s.before.get("power") == "off" for s, _a in said)
    out = [PULL] if moving else ["The 12 V stays off today: no servo can hold or move. Something that smells, smokes or gets warm: pull the USB cable."] if dark else [
        "Today no program switches a servo on, but they have 12 V. One that goes stiff, "
        "or something that smells, smokes or gets warm: pull the 12 V plug."]
    for by, where in ((announce.SERVOS, "SW1 in the set-up position, today's driver"), (announce.ASKS, "SW1 in the set-up position, today's driver"),
                      (announce.BOARD, "SW1 in the ESP32 position, the board")):
        if by in moving:
            names = [s.name for s, a in said if a.claw is not None and a.by == by]
            out.append(f"**{where}** ({', '.join(names)}): {announce.CTRL_C[by]}")
    stops = {}
    for s, a in said:
        if a.claw is not None and a.by == announce.BOARD:
            stops.setdefault(a.stop or announce.COLLISION, []).append(s.name)
    out += [text + (f" ({', '.join(names)})" if len(stops) > 1 else "") for text, names in stops.items()]
    alone = {s.command(BY_HAND, s.left([], BY_HAND))[0][:-3] for s, a in said if a.claw is not None and a.by == announce.BOARD}
    again = any(hasattr(importlib.import_module(program), name) for program in alone for name in ("CASES", "ITEMS"))
    return out + ([WORDS] if moving else []) + ([AGAIN] if again else []) + ([WAITS] if announce.BOARD in moving else [])


HANGS = (f"**How low the arm may hang** below its goals: until `loops` has measured this arm, at most what the tower protection counts on ({hat_bars.SAG_FACTOR} times its "
         f"drawing; at HOME {hat_bars.SAG_FACTOR * hat_bars.sag_ticks([hat_bars.convert.rad_to_tick(q, 1) for q in hil.hat_arm.HOME])[2]:.0f} ticks at the elbow, under 4 "
         "degrees), after it this arm's own number. A program that says „the arm hangs low“ has found no bad stop: tell the build session, and no program beside the tower.")
YOURS = ("**One decision is yours, and it comes here.** After `stops-254` and `stops-254t` the screen says how many centimetres the claw ran on after a stop at full speed, "
         f"beside the numbers that were computed. The program calls that neither good nor bad: you say what is all right (`{x5.DECISION}`). Tell the build session the "
         "number, like „… cm are all right“. Until then the new app cannot be released.")


LEGS = ("**What is not here yet**: X11's 180 legs. The app itself drives them (programs, the jog, replays, the glides), and until every one of them was without a false trip the stop "
        "guards teleoperation alone.")


def hands_of(steps):
    """[(word, what he does)] of every change on the way through ``steps``, in the table's order."""
    have, seen = {}, {}
    for step in steps:
        for change in before.changes(have, step.before):
            have[change.thing] = change.state
            seen[change.word] = change.does
    order = [state.word for state in before.POWER.values()] + [state.word for states in before.THINGS.values() for state in states.values()]
    return [(word, seen[word]) for word in dict.fromkeys(order) if word in seen]


def page(number):
    """The sitting on paper (Markdown): the program's own steps and its programs' own words, so the two never differ."""
    about = SITTINGS[number]
    sure = [s for s in about.steps if s.needed is not capped]
    minutes = with_reserve(sure)
    out = [f"# Sitting {number}: {about.title}", "", about.about, "",
           f"**About {minutes // 60} h {minutes % 60:02d} min.** You can stop after any step, or in the middle of one, and go on another day: what is "
           "recorded is not asked again.", "", "**On the table**", ""]
    out += [f"- {line}" for line in about.table]
    out += ["", "**What your hands do before a step.** The screen asks for it, one thing at a time, and only for what is not so already. You do it and type the "
            "word.", ""] + [f"- `{word}`: {does}" for word, does in hands_of(about.steps)]
    out += ["", "**The 12 V, and the ways out. Read this first**", ""] + [f"- {line}" for line in ways_out(number)]
    out += ["", "**Start** (in the repository's folder; the first time `python native/bench/sitting.py rig`)", "", "```",
            f"python native/bench/sitting.py {number}", "```", "", "It names each step, asks for what your hands do and flashes the board. `go` starts "
            "the step, `s` leaves it out for now, `q` ends the sitting.", "", "| Step | Min | Your hands first | What happens | You should see | If not |",
            "|---|---|---|---|---|---|"]
    have = {}
    for s in about.steps:
        only = " (only if the program asks for it)" if s.needed is capped else ""
        todo = before.changes(have, s.before)
        have.update({change.thing: change.state for change in todo})
        out.append(f"| {s.name} | {s.minutes} | {', '.join(f'`{change.word}`' for change in todo)} | {s.what}{only} | {s.see} | {s.otherwise} |")
    moving = [(s.name, a) for s in about.steps for a in [of_the_page(s.name)] if a.claw is not None]
    if moving:
        out += ["", "**What moves, how far and how fast**", "", f"{announce.STAND} {announce.UNDER} The numbers are the claw's; the programs say them again "
                "before they start.", ""]
        same = {}
        for name, a in moving:
            same.setdefault((a.what, str(a.claw), "" if a.under == announce.UNDER else f" {a.under}"), []).append(name)
        out += [f"- **{', '.join(names)}**: {what} {claw[0].upper()}{claw[1:]}.{under}" for (what, claw, under), names in same.items()]
    if number == 3:
        out += ["", HANGS, "", YOURS]
    if number == 7:
        out += ["", LEGS]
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
        if s.before.get("sw1") == USB:
            last = None
        argv = s.command(BY_HAND, s.left([], BY_HAND))
        out.append(printable(argv if "--arm-serial" in argv else [*argv, "--arm-serial", "V1-0001"]))
    return "\n".join(out + ["```", "", "</details>", ""])


# ── how a step ends ─────────────────────────────────────────────────────────
class End(NamedTuple):
    """What a program left when a step is not complete: its new records."""
    step: Step
    run: list

    @property
    def failed(self):
        return [f for d in self.run for f in records.wrong(d)]

    @property
    def not_measured(self):
        """{case: why} of what this computer or its line held up, three times one after the other (``hat_arm.run_cases``)."""
        return {case: d["summary"]["not_run"][case] for d in self.run for case in d["summary"].get("not_measured", ())}


# (its name, when it is so, what he reads). The first that is so is said, so each may count on none above it being so; ``test_native_bench_endings.py`` holds
# every sentence against boards and computers of which it is known what is wrong with them.
ENDS = (
    ("nothing was measured", lambda end: not end.run,
     lambda end: "It measured nothing: its last line, above, says why. Put right what that line names; r starts it again."),
    ("the arm hangs low", lambda end: end.run[-1]["summary"].get("hangs"),
     lambda end: hat_bars.hanging(end.run[-1]["summary"]["hangs"])),
    ("something failed", lambda end: end.failed,
     lambda end: ("" if any(d["verdict_by_script"] == "fail" for d in end.run) else f"Not right: {'; '.join(end.failed)}. ") + f"{end.step.failed or end.step.otherwise}."),
    ("not measured", lambda end: end.not_measured,
     lambda end: f"{'; '.join(f'{case}: {why}' for case, why in end.not_measured.items())}. So nothing is known, neither good nor bad. "
                 f"{hat_arm.QUIETER} r measures it again."),
    ("he ended it", lambda end: records.ended(end.run[-1]["summary"]) in ("Ctrl+C", "a closed console"),
     lambda end: "You ended it. The lines above say whether the arm still stands. What was measured until then is kept; r runs what is left."),
    ("the program broke off", lambda end: records.ended(end.run[-1]["summary"]),
     lambda end: f"The program broke off by itself: {records.ended(end.run[-1]['summary'])}. Send its last lines to the build session; next goes on without it."),
    ("something is left", lambda end: True,
     lambda end: "Nothing failed. Why something is left stands above; r runs it once more."),
)


class Runner:
    """``start(argv) -> exit code`` runs one program; ``board()`` asks the board what it runs: its HELLO_ACK, None without an answer."""

    def __init__(self, number, rig, *, ask=keyboard.ask, say=print, start=None, board=None):
        self.number, self.rig, self.ask, self.say = number, rig, ask, say
        self.steps = SITTINGS[number].steps
        self.start = start or self._start
        self.board = board or self._board
        self.on_chip = None           # (image, its hash) that flash_image.py read back or wrote in this sitting
        self.have = {}                # {thing: state} as he said it in this sitting; what is missing nobody knows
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

    def adopt(self):
        """What a program that ended without a word had saved: its record up to then, and a trip of the collision stop he was being asked about."""
        for folder in record.adopt_open(self.rig.get("records_dir")):
            self.say(f"An earlier run ended without a word; its record up to then: {folder}")

    def next(self, docs):
        for step in self.steps:
            if step.name not in self.skipped and state_of(step, docs, self.rig)[0] == "next":
                return step
        return None

    def ready(self, step):
        """The plugs, the switch and the image as the step needs them; False when they are not. A trial's value is gone with the 12 V: while one is
        open nothing is asked about it, nor about a plug, which would want it off."""
        want = step.before
        if self.have and open_trial(self.rig) is not None:        # a sitting that has heard nothing yet knows of no plug (``put_back_first``)
            want = {k: v for k, v in want.items() if k != "power" and k not in before.PLUGS}
        for change in before.changes(self.have, want):
            keyboard.go(self.ask, change.question(self.have.get("power")))
            self.have[change.thing] = change.state
        if step.image is None or step.before.get("sw1") != ESP32:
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
            # a run made with it counts only if the 12 V was on until now; and on another day nothing is plugged in
            if not self.have and keyboard.yes(self.ask, "Has the 12 V stayed on since then, and is every plug still in? (y/n) "):
                self.have = {thing: back.before[thing] for thing in ("usb", "servo")}
            self.ready(back)
            self.start(command_of(back, self.rig, []))
            if open_trial(self.rig) is not None:
                self.ask("The trial is still open. Read the words above, put right what they name, then press Enter ")

    def what_now(self, step, docs, before):
        """What to do when a step's program has ended and not everything is recorded: he does what the last line says. It speaks of this run (``before``: the
        records there were)."""
        end = self.end(step, docs, before)
        return next(words(end) for _name, holds, words in ENDS if holds(end))

    def end(self, step, docs, before):
        return End(step, [d for d in docs if d["record_id"] not in before and d["gate"] != trips.GATE])

    def recorded(self, step, docs, before, code):
        """What else there is to say of a step that is complete: a record can be whole, and not everything in it right; and a program can fail after its record. None: nothing."""
        end = self.end(step, docs, before)
        if end.failed or end.not_measured:
            return f"But not everything in it is {'right' if end.failed else 'measured'}. {self.what_now(step, docs, before)}"
        if code:
            return f"But the program did not come to its end (exit code {code}): its last lines, above, say why, and whether the arm still stands. Do what they say first."
        return None

    def last_words(self):
        """Of a sitting he ended with Ctrl+C: what is recorded, whether the arm may still stand, and what the servos carry."""
        name, words = open_trial(self.rig), "The sitting stops here. What is recorded is not asked again."
        if self.have and self.have.get("power") is None:
            words += f"\n{before.POWER['off'].does}." if name is None else f"\n{before.STANDS}"
        return words + (f"\nThe servos may still carry the trial value „{name}“, as long as the 12 V is on. The next sitting puts the old one back first." if name else "")

    def leave_out(self, step):
        """For this sitting. A trial's run that is left out takes its „set" with it, or that one would come again and again."""
        self.skipped |= {step.name, step.name.replace("-run", "-set")}

    def run(self):
        """Step after step until everything is done, or the operator stops. 0 when nothing is left."""
        self.adopt()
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
            known = {d["record_id"] for d in docs}
            code = self.start(argv)
            self.adopt()
            # one that failed may have said „switch the 12 V off", or left the arm standing; and one that broke off may have had a cable out, or SW1 over
            for thing in () if code == 0 else ("power",) if code == 1 else ("power", "usb", "servo", "sw1"):
                self.have.pop(thing, None)
            if step.reflashes:
                self.on_chip = None
            docs = self.docs()
            still = step.left(docs, self.rig)
            if not still:
                more = self.recorded(step, docs, known, code)
                self.say(f"{step.name}: recorded." + (f" {more}" if more else ""))
                if more:
                    keyboard.choose(self.ask, "next goes on with the next step: ", ("next",))
                continue
            self.say(f"{step.name} is not complete{f' (exit code {code})' if code else ''}; left: {', '.join(still)}.\n  {self.what_now(step, docs, known)}")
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


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("what", choices=["rig", "changed", *(str(n) for n in SITTINGS)], help="rig, changed, or the sitting's number")
    ap.add_argument("--list", action="store_true", help="only say what is done and what is left")
    ap.add_argument("--page", action="store_true", help="print the sitting's page")
    ap.add_argument("--records-dir", default=None)
    ap.add_argument("--rig", default=RIG, help=argparse.SUPPRESS)
    return ap.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    try:
        return does(args)
    except (KeyboardInterrupt, EOFError):
        print("\nThe sitting stops here. What is recorded is not asked again." if args.what.isdigit() else "\nIt stops here: nothing was changed.")
        return 1


def does(args):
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
    runner = Runner(number, rig)
    try:
        return runner.run()
    except (KeyboardInterrupt, EOFError):
        print(f"\n{runner.last_words()}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
