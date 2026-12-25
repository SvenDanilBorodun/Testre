# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Bench P7: 50 updates of the HAT's firmware with the power cut in the middle, and what the board must refuse (spec B, B10;
appendix proofs §2). The arm lies limp without its 12 V, or is not there at all.

    native/bench/images.sh p7                       on the Docker machine: the image the board runs, and its updates
    python native/bench/p7_ota_power_cut.py --bench --port COM5 --arm-serial V1-0001 --image-sha256 <app sha256>

The updates are copies of the image that runs (only the build number changes), signed with a key that lived for that build
alone (``--prepare``). For every cut the program sends one and says when to pull the plug: it draws a moment (somewhere in the
transfer, in the check of the image, in the first start of the new one, or in its confirm), and prompts just before it.
``--off`` and ``--on`` name commands that switch a relay instead; then nobody has to stand there. The board has ONE supply all
the while, the USB cable in its ESP32 socket, and pulling it is the cut: its 12 V and the cable in its servo socket would each
keep it alive. After each cut the board must answer, run an image we know, and take the rest of the update.

Every cut is a case of its own (``--cases``), so a run that breaks off goes on another day, also on a board that was flashed anew
meanwhile: its settings remember the highest number it ran, and the program goes on above it. The record names the update's code and ground
(``update_ground``, ``hat_a/tools/update_ground.py``): what was proved here holds for every firmware that has the same.

**Bar.** Never a board that does not answer; never an image we did not send; never a restart nobody ordered. After a cut the
board has to say that it was switched on (a board that never went off was kept alive by another supply: that cut is not done), and
an answer that stays away before the plug was pulled is the board's fault, never the cut's. ``trials-cut-off`` ends one good
image on trial, ``TRIALS`` times, ``trials-restarted`` does it with a restart that was asked for, and it has to be taken after
them all the same: neither says anything about an image. An older image and one with a wrong signature are refused; the image that fails
its self-test rolls back and is refused after ``TRIALS`` times. No chunk is answered later than the arm link waits. The arm
stays limp throughout. The record also says how long the longest flash operation stopped the board
(``longest_flash_operation_us``): half of the task watchdog's second is the most it may be.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import shlex
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import flash_image  # noqa: E402
from lib import announce, bench_bus, hat_arm, hat_link, hat_update, keyboard  # noqa: E402
from lib.hat_arm import G, BenchStop, NotDone, PortGone, code_name  # noqa: E402
from lib.hat_update import RESTART_S, Sender, fwimage, image_build  # noqa: E402

GATE = "P7"
IMAGE = "p7"                         # what a record calls the board's image: its version counts up with every update that gets through
TRIALS = 3                           # core/dfu.h BP_DFU_TRIALS: so many an image has to end by itself to be refused for good
CUTS = 50 - TRIALS                   # one by one; the others are ``trials-cut-off``
CASES = (*(f"cut-{n:02d}" for n in range(1, CUTS + 1)), "trials-cut-off", "trials-restarted", "refused-images", "failing-image")
COPIES, FAILING = 60, 5              # every update that got through needs the next copy, and a board keeps what it has refused for good
MOMENTS = (("transfer", 6), ("check", 2), ("first start", 2), ("confirm", 2))
BACK_S = 120.0                       # the operator plugs it back in
PENDING, ROLLED_BACK = G.OTA_STATE_PENDING_VERIFY, G.OTA_STATE_ROLLED_BACK
SUPPLY = (1, 9)                      # esp_reset_reason_t: switched on, or a supply that sagged while it was plugged in
ON_TRIAL = "on trial"
ORDER = 0x7FFF0000                   # the cmd_id of the command whose answer the cut may swallow
UPDATES = os.path.join(flash_image.IMAGES, "p7", "updates")
ALIVE = ("the board never lost its power: something else feeds it. Its 12 V off, and no second USB cable in the HAT; the one in its ESP32 socket is the one "
         "to pull")
COLUMNS = ("moment", "at_byte", "delay_s", "from", "to", "runs", "state", "reset")


class Power:
    """The board's one supply, its USB cable: by a relay's commands or by hand."""

    def __init__(self, arm, ask, off=None, on=None):
        self.arm, self.ask, self.off, self.on = arm, ask, off, on

    def cut(self, what):
        if self.off:
            subprocess.run(shlex.split(self.off), check=True)  # noqa: S603 - the operator's own command
        else:
            self.arm.say(f">>> NOW: pull the USB cable ({what})")

    def back(self):
        if self.on:
            subprocess.run(shlex.split(self.on), check=True)  # noqa: S603
        else:
            keyboard.go(self.ask, "Is it out? Wait 3 s, plug it in again, and take your hand back to it. Type in and Enter ")

    def alone(self):
        """The cut was none. Said at once, or fifty of them would be pulled for nothing. A board that met the arm while its 12 V was on takes
        no update without it before it has begun anew."""
        if not self.off:
            keyboard.go(self.ask, f"{ALIVE[0].upper()}{ALIVE[1:]}. Then that one out, wait 3 s, and in again. Type alone and Enter when all of it is done ")


def gone(arm):
    """The board is off: the port broke, or it says nothing for a second."""
    try:
        mark = arm.mark()
        return not arm.run(1.0, until=lambda: any(n == "STATE" for _at, n, _f in arm.heard[mark:]))
    except OSError:
        return True


def by_itself(arm, where):
    """The board stopped answering and nobody had been told to pull a plug: what became of it. None: the plug came early."""
    before = arm.hello["boot_id"]
    try:
        ack = arm.connect(within_s=RESTART_S)
    except PortGone:
        return None                                 # the USB cable is out
    except BenchStop as exc:
        return f"THE BOARD DOES NOT ANSWER any more {where}, and nobody pulled a plug: {exc}"
    if ack["boot_id"] == before:
        return f"no answer {where}, and the board had not restarted"
    if ack["reset_reason"] in SUPPLY:
        return None
    return f"the board restarted itself {where}: {hat_update.reset_name(ack['reset_reason'])}"


def answering(arm):
    """The servos that say something: with the 12 V off nobody does."""
    seen = arm.seen()
    return [] if seen is None else [sid for sid in range(1, hat_arm.N + 1) if sid not in seen.silent]


def fed_on(arm, power):
    """The board never was off: what the case is called, once nothing else feeds it."""
    arm.disconnect()
    arm.plugged_in_again(power.alone, power.back, within_s=BACK_S)
    return NotDone(ALIVE)


class Fault(BenchStop):
    """What the board did, in words."""


class Images:
    """The signed copies, oldest first, and those that fail their self-test."""

    def __init__(self, folder):
        try:
            names = sorted(name for name in os.listdir(folder) if name.endswith(".bin"))
        except OSError as exc:
            raise BenchStop(f"no updates in {folder} ({exc}): native/bench/images.sh p7 builds them on the Docker machine") from exc
        self.copies, self.failing = [], []
        for name in names:
            with open(os.path.join(folder, name), "rb") as fh:
                (self.failing if name.startswith("failing") else self.copies).append(fh.read())
        self.copies.sort(key=image_build)
        self.failing.sort(key=image_build)
        self.floor = 0                              # the highest number this board's settings said no to

    def next(self, arm):
        """The oldest copy the board takes. One that esptool wrote anew runs an old image and remembers the highest number it ever ran."""
        for data in self.copies:
            if image_build(data) <= max(self.floor, arm.hello["build_number"]):
                continue
            got = offered(arm, data)
            arm.connect()                           # a new session ends what the offer began
            if got == "dfu_state":
                raise NotDone("the board does not know that the arm is limp: a servo has torque, or says nothing any more. The arm limp and its 12 V off, then the USB "
                              "cable out once, and in again")
            if got != "downgrade":
                return data
            self.floor = image_build(data)
        raise NotDone("no copy is left that this board takes: native/bench/images.sh p7 makes new ones")


def offered(arm, data):
    """The board's word on ``data``. An update before this one that was not cut after all left an image that waits for its start, or is on trial: a
    restart and a confirm settle that, and a board that still says so then would say it for ever."""
    got = answered(Sender(arm).offer(data))
    if got != "dfu_unconfirmed":
        return got
    if arm.hello["ota_state"] != PENDING:
        Sender(arm).restart()
    if arm.hello["ota_state"] == PENDING:
        answered(Sender(arm).confirm())
    got = answered(Sender(arm).offer(data))
    if got == "dfu_unconfirmed":
        raise Fault(f"build {arm.hello['build_number']} runs, nothing is on trial, and the board refuses every update: dfu_unconfirmed")
    return got


def answered(got):
    """``got``, where nobody pulls a plug: no answer at all is no verdict on an update."""
    if got is None:
        raise BenchStop("no answer")
    return got


def unasked(arm, power, where, exc):
    """The board stopped answering where nobody is told to pull a plug: its fault (``Fault``), or the cable in again."""
    wrong = by_itself(arm, where)
    if wrong:
        raise Fault(wrong) from exc
    arm.disconnect()
    arm.plugged_in_again(power.back, power.back, within_s=BACK_S)


def next_image(arm, power, images):
    """``images.next``. A cable that came out too early, once, is put in again first."""
    for again in (True, False):
        try:
            return images.next(arm)
        except (NotDone, Fault):
            raise
        except (OSError, BenchStop) as exc:
            unasked(arm, power, "at the first words of an update", exc)
            if not again:
                raise NotDone("the cable came out twice before the screen said NOW") from exc


def one_cut(arm, power, images, rng, moment=None):
    """(numbers, [failures]) of one update that loses its power, at ``moment`` or one that is drawn."""
    data = next_image(arm, power, images)
    running = arm.hello["build_number"]
    build, sender = image_build(data), Sender(arm)
    moment = moment or rng.choices([m for m, _w in MOMENTS], [w for _m, w in MOMENTS])[0]
    at = rng.randrange(0, len(data), 512) if moment == "transfer" else None
    delay = rng.random() * {"check": 1.0, "first start": 1.5, "confirm": 0.4}.get(moment, 0.0)
    told = {"moment": moment, "at_byte": at, "delay_s": round(delay, 2), "from": running, "to": build}
    pulled = []                                     # the order to pull the plug was given

    def pull(what):
        pulled.append(what)
        power.cut(what)

    def each(offset):
        told["sent"] = offset
        if offset == at:
            pull(f"at byte {offset}")

    def update():
        """Up to the cut: the first answer that is not ``ok``, None for one that never came."""
        got = sender.begin(data)
        got = sender.data(data, each) if got == "ok" else got
        if got == "ok" and moment != "check" and not pulled:
            got = sender.end()
        if got != "ok" or pulled:
            return got
        if moment in ("confirm", ON_TRIAL):
            sender.restart()
            arm.run(1.5)
        if moment == ON_TRIAL:
            pull(moment)
            return "ok"
        name = {"check": "DFU_END", "first start": "REBOOT", "confirm": "DFU_CONFIRM"}[moment]
        mark = arm.mark()
        arm.link.send(name, {"cmd_id": ORDER, **({"build_number": build} if moment == "confirm" else {})})
        arm.run(delay)
        for fields in arm.named("ACK", mark):
            if fields["cmd_id"] == ORDER and fields["result"]:
                return code_name(fields["result"])
        pull(moment)
        return "ok"
    try:
        got = update()
    except (OSError, BenchStop):
        got = None
    failures = sender.late()
    if not pulled:
        if got is not None:
            return told, [*failures, f"the update to build {build} was refused before the cut: {got}"]
        itself = by_itself(arm, f"after byte {told.get('sent', 0)} ({moment})")
        if itself:
            return told, [*failures, itself]
    else:
        end = arm.clock.now() + BACK_S
        while not gone(arm):
            if arm.clock.now() > end:
                raise fed_on(arm, power)
    boot = arm.hello["boot_id"]
    arm.disconnect()
    try:
        ack = arm.plugged_in_again(power.back, power.back, within_s=BACK_S)
    except PortGone:
        raise
    except BenchStop as exc:
        return told, failures + [f"THE BOARD DOES NOT ANSWER after a cut in the {moment}: {exc}"]
    told.update(runs=ack["build_number"], state=ack["ota_state"], reset=ack["reset_reason"], **sender.times())
    if ack["boot_id"] == boot:
        raise fed_on(arm, power)
    if ack["reset_reason"] not in SUPPLY:
        failures.append(f"it does not come from the cut: {hat_update.reset_name(ack['reset_reason'])}")
    if ack["build_number"] not in (running, build):
        failures.append(f"build {ack['build_number']} runs, neither the old {running} nor the new {build}")
    if moment == ON_TRIAL and (ack["build_number"] != running or ack["ota_state"] == PENDING):      # „rolled back" says the first start alone: a plug bounces
        failures.append(f"switched off on trial, build {ack['build_number']} runs (state {ack['ota_state']}), not {running}")
    if ack["ota_state"] == PENDING:
        got = Sender(arm).confirm()
        if got != "ok":
            failures.append(f"build {ack['build_number']} on trial was not confirmed: {got}")
    if ack["torque_mask"]:
        failures.append(f"the arm holds after the cut: torque {ack['torque_mask']:#x}")
    return told, failures


def trials_cut_off(arm, power, images, rng):
    """One good image, cut off ``TRIALS`` times on trial, and taken after that: (numbers, [failures], [rows])."""
    rows, failures, tried = [], [], set()
    for n in range(1, TRIALS + 1):
        told, wrong = one_cut(arm, power, images, rng, ON_TRIAL)
        rows.append(told)
        tried.add(told["to"])
        failures += [f"{n}. time: {text}" for text in wrong]
        if wrong:
            return {"cuts": rows}, failures, rows
    data, sender = next_image(arm, power, images), Sender(arm)
    got = answered(sender.install(data))
    if got == "ok":
        got = answered(sender.confirm()) if sender.restart()["build_number"] == image_build(data) else "not started"
    if tried != {image_build(data)}:
        failures.append(f"the images cut off were {sorted(tried)}, the one offered after them is {image_build(data)}")
    if got != "ok":
        failures.append(f"build {image_build(data)}, cut off {TRIALS} times on trial, was answered {got} afterwards")
    # the slowest of its four whole updates: what ``proposed_values.py`` reads
    times = {k: max((t[k] for t in (*rows, sender.times()) if t.get(k) is not None), default=None) for k in ("chunk_worst_ms", "end_ms")}
    return {"cuts": rows, "taken_after_them": got, **times}, failures + sender.late(), rows


def trials_restarted(arm, power, images):
    """One good image, its trial ended ``TRIALS`` times by a restart somebody asked for, and taken after that: (numbers, [failures])."""
    data, before, told = next_image(arm, power, images), arm.hello["build_number"], {"after": []}
    build, sender = image_build(data), Sender(arm)
    for n in range(1, TRIALS + 2):
        got = answered(sender.install(data))
        if got != "ok":
            return dict(told, install=got), [f"build {build}, given up {n - 1} times by a restart that was asked for, was answered {got}"]
        ack = sender.restart()
        if (ack["build_number"], ack["ota_state"]) != (build, PENDING):
            return told, [f"installed the {n}. time, build {ack['build_number']} runs (state {ack['ota_state']}), not {build} on trial"]
        if n > TRIALS:
            got = answered(sender.confirm())
            return dict(told, taken_after_them=got, **sender.times()), sender.late() + ([] if got == "ok" else [f"build {build} was not confirmed: {got}"])
        ack = sender.restart()
        told["after"].append([ack["build_number"], ack["ota_state"], ack["reset_reason"]])
        if (ack["build_number"], ack["ota_state"]) != (before, ROLLED_BACK):
            return told, [f"restarted on trial, build {ack['build_number']} runs (state {ack['ota_state']}), not {before} rolled back"]


def ground_of(args):
    """The ``update_ground`` of the image the board runs: the build that lies beside its updates."""
    path = os.path.join(os.path.dirname(os.path.abspath(args.images)), flash_image.MANIFEST)
    try:
        with open(path, encoding="utf-8") as fh:
            about = json.load(fh)
        ground, app = about["update_ground"], about["app_sha256"]
    except (OSError, ValueError, KeyError) as exc:
        raise BenchStop(f"{path} does not say which update this image has ({type(exc).__name__}): native/bench/images.sh p7 makes the folder anew") from exc
    if args.image_sha256 and args.image_sha256 != app:
        raise BenchStop(f"the updates in {args.images} belong to another image than the one on the board: flash p7 again (native/bench/flash_image.py)")
    return ground


def refused_images(arm, power, images):
    """The oldest copy, which this board ran or passed long ago, and a new one with a wrong bit in its signature."""
    newer, numbers, failures = next_image(arm, power, images), {}, []
    running = arm.hello["build_number"]
    for name, data, want in (("an older image", images.copies[0], "downgrade"),
                             ("a wrong signature", newer[:-1] + bytes([newer[-1] ^ 1]), "dfu_signature")):
        numbers[name] = got = answered(Sender(arm).install(data))
        if got != want:
            failures.append(f"{name} (build {image_build(data)} on {running}) was answered {got}, not {want}")
    return numbers, failures


def failing_image(arm, failing):
    """The image that refuses itself: rolled back at its first start, taken again, and refused after ``TRIALS`` times."""
    told, failures = {"after": [], "again": None}, []
    # what this board has refused for good on another day it refuses today
    data = next((d for d in failing if offered(arm, d) != "dfu_rejected"), None)
    before, sender = arm.connect()["build_number"], Sender(arm)
    if data is None:
        raise NotDone("no failing image is left that this board has not refused for good: native/bench/images.sh p7 makes new ones")
    for n in range(1, TRIALS + 1):
        got = answered(sender.install(data))
        if got != "ok":
            return dict(told, install=got), [*failures, f"the failing image was not taken the {n}. time: {got}"]
        ack = sender.restart()
        told["after"].append([ack["build_number"], ack["ota_state"], ack["reset_reason"]])
        if (ack["build_number"], ack["ota_state"]) != (before, ROLLED_BACK):
            failures.append(f"after its first start build {ack['build_number']} runs (state {ack['ota_state']}), not {before} rolled back")
            return told, failures
    again = answered(sender.offer(data))
    if again != "dfu_rejected":
        failures.append(f"offered again after {TRIALS} failures it was answered {again}, not dfu_rejected")
    return dict(told, again=again), failures


def tells(case):
    return {"trials-cut-off": f"{TRIALS} cuts on one image, each when its first start is over; then it has to be taken all the same",
            "trials-restarted": "no hands: one good image, given up three times by a restart, has to be taken all the same",
            "refused-images": "no hands: what the board must refuse", "failing-image": "no hands: an image that fails its own test"}.get(
        case, "pull the USB cable when the screen says NOW")


def cuts_of(cases):
    return sum(TRIALS if case == "trials-cut-off" else case.startswith("cut-") for case in cases)


def announcement(args):
    n = cuts_of(args.cases)
    hands = ("your hands do nothing" if not n else f"it loses its power {n} time{'s' if n > 1 else ''}, " + (
        "a relay switches its USB cable" if args.off else "each time the screen says NOW, and not before, you pull its USB cable; when it asks, in again"))
    return announce.Announcement(f"The board gets one update after the other: {hands}. An arm on it has to lie limp, and nothing here switches it on.", None, announce.LIMP)


def run(arm, args, started_at, ask=keyboard.ask, script=__file__, power=None):
    ack = arm.connect()
    arm.say(hat_link.describe_hello(ack))
    if ack["variant"] != G.VARIANT_BENCH:
        raise BenchStop("P7 runs on its own bench image: flash p7 first (native/bench/flash_image.py)")
    found = arm.seen()
    if found is not None and found.on:
        raise BenchStop(f"servo(s) {bench_bus.named(found.on)} say that their torque is on: put the arm down and let it go limp first; an update never runs under power")
    if ack["ota_state"] == PENDING and Sender(arm).confirm() != "ok":
        raise BenchStop("the running image is on trial and cannot be confirmed")
    images, ground = Images(args.images), ground_of(args)
    arm.say("\n".join(announcement(args).lines()))
    if power is None:
        power = Power(arm, ask, args.off, args.on)
        if not args.off and cuts_of(args.cases):
            keyboard.go(ask, "The 12 V is off, one USB cable is in, the one in the ESP32 socket, and your hand can reach it? The HAT has two USB sockets side by side, and the board "
                             "answers, so the cable is in the right one now: a piece of tape beside it, for it goes back into that one every time, and into the same socket of "
                             "the computer. Type cut and Enter ")
    if cuts_of(args.cases):
        if answering(arm):                          # servos speak only under the 12 V
            if args.off:
                raise BenchStop(ALIVE)
            fed_on(arm, power)
        if not answering(arm):
            bench_bus.POWER.without()

    def one(case):
        rng = random.Random(f"{args.seed}/{case}")
        del arm.heard[:]                            # an hour and a half of STATEs, and nobody asks for those of another case
        try:
            if case == "trials-cut-off":
                numbers, failures, rows = trials_cut_off(arm, power, images, rng)
            elif case == "trials-restarted":
                (numbers, failures), rows = trials_restarted(arm, power, images), []
            elif case == "refused-images":
                (numbers, failures), rows = refused_images(arm, power, images), []
            elif case == "failing-image":
                (numbers, failures), rows = failing_image(arm, images.failing), []
            else:
                numbers, failures = one_cut(arm, power, images, rng)
                rows = [numbers]
        except (NotDone, Fault, PortGone):
            raise
        except (OSError, BenchStop) as exc:
            unasked(arm, power, "in this case", exc)
            raise NotDone("a plug came out in a part in which nobody pulls one") from exc
        longest = hat_update.longest_flash_us(arm.heard)
        return dict(numbers, longest_flash_operation_us=longest), failures, [[case, *(row.get(k, "") for k in COLUMNS)] for row in rows]

    def finish(summary, _rows):
        for key in ("longest_flash_operation_us", "chunk_worst_ms", "end_ms"):
            summary[key] = max((case[key] for case in summary["cases"].values() if case.get(key) is not None), default=None)
        if summary["longest_flash_operation_us"] is None:
            summary["not_run"]["the flash's longest operation"] = "no cycle of the board was late: was a whole sector erased?"

    verdict, _summary = hat_arm.cases_run(
        GATE, script, arm, args, started_at, ask, image=IMAGE, parameters={"cases": list(args.cases), "seed": args.seed, "relay": bool(args.off), "update_ground": ground}, cases=args.cases,
        every_case=CASES, one=one, between=lambda: arm.state(), tells=tells, finish=finish, tables=lambda rows: {"cuts": (["case", *COLUMNS], rows)},
        bar={"cuts": CUTS + TRIALS, "chunk_ack_ms": hat_update.CHUNK_BAR_S * 1000, "bricked": 0, "trials": TRIALS})
    return verdict


def prepare(image, failing, key, out):
    """The updates of ``image`` and of ``failing`` (the same build with ``--fail-self-test``), signed: openssl alone gets the key's path."""
    os.makedirs(out, exist_ok=True)
    with open(image, "rb") as fh:
        own = fh.read()
    with open(failing, "rb") as fh:
        bad = fh.read()
    first = image_build(own)
    updates = [(f"b{first + n:05d}.bin", own, first + n) for n in range(COPIES)]
    updates += [(f"failing-{n + 1}.bin", bad, first + COPIES + n) for n in range(FAILING)]
    for name, source, build in updates:
        copy = os.path.join(out, name)
        with open(copy, "wb") as fh:
            fh.write(fwimage.changed(source, build=build))
        done = subprocess.run(["openssl", "dgst", "-sha256", "-sign", key, copy], capture_output=True)  # noqa: S603, S607
        if done.returncode:
            os.unlink(copy)
            raise SystemExit("openssl could not sign with the bench key")
        with open(copy, "ab") as fh:
            fh.write(bytes(4) + hat_update.sig_der_to_raw.der_to_raw(done.stdout))
    print(f"{len(updates)} signed updates in {out}")


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    hat_arm.add_arguments(ap)
    ap.add_argument("--cases", type=lambda s: s.split(","), default=list(CASES), help="cut-01 to cut-%d, %s" % (CUTS, ", ".join(CASES[CUTS:])))
    ap.add_argument("--images", default=UPDATES, help="the folder that images.sh p7 filled")
    ap.add_argument("--seed", type=int, default=random.SystemRandom().randrange(1 << 31))
    ap.add_argument("--off", default=None, help="a command that cuts the USB cable's 5 V (a relay)")
    ap.add_argument("--on", default=None, help="and on again")
    args = ap.parse_args(argv)
    if bool(args.off) != bool(args.on):
        ap.error("--off and --on go together")
    if not set(args.cases) <= set(CASES):
        ap.error(f"cases are {', '.join(CASES)}")
    return args


def main(argv=None, opener=None):
    argv = sys.argv[1:] if argv is None else argv
    if "--prepare" in argv:
        ap = argparse.ArgumentParser(description="The updates for P7; images.sh calls it")
        ap.add_argument("--prepare", action="store_true")
        ap.add_argument("--image", required=True, help="the unsigned bench image the board will run")
        ap.add_argument("--fail-image", required=True, help="the same build with --fail-self-test")
        ap.add_argument("--key", required=True, help="the bench key compiled into both (never the release key)")
        ap.add_argument("--images", required=True, help="the folder for the signed updates")
        args = ap.parse_args(argv)
        prepare(args.image, args.fail_image, args.key, args.images)
        return 0
    args = parse_args(argv)
    return hat_arm.main(run, args, GATE, __file__, {"cases": list(args.cases), "seed": args.seed}, opener)


if __name__ == "__main__":
    sys.exit(main())
