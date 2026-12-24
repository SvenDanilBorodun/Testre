# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Bench P7: 50 updates of the HAT's firmware with the power cut in the middle, then an image that fails its self-test
(spec B, B10; appendix proofs §2).

The board runs a ``bench`` image built with the session's bench key. ``--prepare`` makes what is needed from it: newer
copies of the same image (only the build number changes) signed with that key by the host's openssl. Then::

    python native/bench/p7_ota_power_cut.py --bench --port COM5 --arm-serial V1-0001 --image-sha256 <app sha256> \\
        --images <folder> --fail-image <the signed image built with --fail-self-test>

For every cut the program sends an update and says when to pull the plug: it draws a moment (somewhere in the transfer, in
the check of the image, in the first start of the new one, or in its confirm), and prompts just before it. ``--off``
and ``--on`` name commands that switch a relay instead; then nobody has to stand there. BOTH supplies must go: the USB cable
and the 12 V. After each one the board must answer, run an image we know, and take the rest of the update.

**Bar.** Never a board that does not answer; never an image we did not send; the failing image rolls back and is refused
``dfu_rejected`` from then on; no chunk answered later than the arm link waits (1 s). The arm stays limp throughout. The
record also says how long the longest flash operation stopped the board (``longest_flash_operation_us``): half of the task
watchdog's second is the most it may be.
"""

from __future__ import annotations

import argparse
import os
import random
import shlex
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from lib import hat_arm, hat_link, hat_update  # noqa: E402
from lib.hat_arm import G, BenchStop, NotDone  # noqa: E402
from lib.hat_update import RESTART_S, Sender, fwimage, image_build  # noqa: E402

CUTS = 50
COPIES = 25                          # newer images: every update that got through needs the next one
MOMENTS = (("transfer", 6), ("check", 2), ("first start", 2), ("confirm", 2))
BACK_S = 120.0                       # the operator plugs both back in
PENDING, ROLLED_BACK = G.OTA_STATE_PENDING_VERIFY, G.OTA_STATE_ROLLED_BACK


class Power:
    """Both supplies, by a relay's commands or by hand."""

    def __init__(self, arm, ask, off=None, on=None):
        self.arm, self.ask, self.off, self.on = arm, ask, off, on

    def cut(self, what):
        if self.off:
            subprocess.run(shlex.split(self.off), check=True)  # noqa: S603 - the operator's own command
        else:
            self.arm.say(f">>> NOW: pull the USB cable and switch the 12 V off ({what})")

    def back(self):
        if self.on:
            subprocess.run(shlex.split(self.on), check=True)  # noqa: S603
        else:
            self.ask("Both are off? Wait 3 s, plug both in again and press Enter ")


def gone(arm):
    """The board is off: the port broke, or it says nothing for a second."""
    try:
        mark = arm.mark()
        return not arm.run(1.0, until=lambda: any(n == "STATE" for _at, n, _f in arm.heard[mark:]))
    except OSError:
        return True


def one_cut(arm, power, images, rng, known):
    """(numbers, [failures]) of one update that loses its power."""
    running = arm.hello["build_number"]
    data = next((d for d in images if image_build(d) > running and image_build(d) not in known["refused"]), None)
    if data is None:
        raise NotDone("no newer image is left: --prepare more of them")
    build, sender = image_build(data), Sender(arm)
    moment = rng.choices([m for m, _w in MOMENTS], [w for _m, w in MOMENTS])[0]
    at = rng.randrange(0, len(data), 512) if moment == "transfer" else None
    delay = rng.random() * {"check": 1.0, "first start": 1.5, "confirm": 0.4}.get(moment, 0.0)
    told = {"moment": moment, "at_byte": at, "delay_s": round(delay, 2), "from": running, "to": build}

    def each(offset):
        if offset == at:
            power.cut(f"at byte {offset}")
    try:
        got = sender.begin(data)
        if got == "ok":
            got = sender.data(data, each)
        if moment != "transfer" and got == "ok":
            if moment == "check":
                arm.link.send("DFU_END", {"cmd_id": 0x7FFF0000})
            else:
                got = sender.end()
                if got == "ok" and moment == "confirm":
                    sender.restart()
                    arm.run(1.5)
                    arm.link.send("DFU_CONFIRM", {"cmd_id": 0x7FFF0001, "build_number": build})
                elif got == "ok":
                    arm.link.send("REBOOT", {"cmd_id": 0x7FFF0002})
            if got == "ok":
                arm.clock.sleep(delay)
                power.cut(moment)
        if got not in ("ok", None):
            return told, [f"the update to build {build} was refused before the cut: {got}"]
    except (OSError, BenchStop):
        pass                                        # the plug came a little earlier
    failures = sender.late()
    end = arm.clock.now() + BACK_S
    while not gone(arm):
        if arm.clock.now() > end:
            raise NotDone("the board never lost its power: pull BOTH, the USB cable and the 12 V")
    arm.disconnect()
    power.back()
    try:
        ack = arm.connect(within_s=BACK_S)
    except BenchStop as exc:
        return told, failures + [f"THE BOARD DOES NOT ANSWER after a cut in the {moment}: {exc}"]
    told.update(runs=ack["build_number"], state=ack["ota_state"], **sender.times())
    if ack["build_number"] not in (running, build):
        failures.append(f"build {ack['build_number']} runs, neither the old {running} nor the new {build}")
    if ack["ota_state"] == PENDING:
        got = Sender(arm).confirm()
        if got != "ok":
            failures.append(f"build {ack['build_number']} on trial was not confirmed: {got}")
    if ack["torque_mask"]:
        failures.append(f"the arm holds after the cut: torque {ack['torque_mask']:#x}")
    return told, failures


def failing_image(arm, data):
    """The image that refuses itself: rolled back at its first start, refused from then on."""
    before, sender = arm.hello["build_number"], Sender(arm)
    if image_build(data) <= before:
        raise NotDone(f"the failing image is build {image_build(data)}, the board runs {before}: build it with a higher number")
    got = sender.install(data)
    if got != "ok":
        return {"install": got}, [f"the failing image was not taken: {got}"]
    ack = sender.restart()
    failures = []
    if (ack["build_number"], ack["ota_state"]) != (before, ROLLED_BACK):
        failures.append(f"after its first start build {ack['build_number']} runs (state {ack['ota_state']}), not {before} rolled back")
    again = sender.begin(data)
    if again == "ok":                               # a bench image is judged by its first chunk
        again = sender.data(data)
    if again != "dfu_rejected":
        failures.append(f"offered again it was answered {again}, not dfu_rejected")
    return {"after": ack["build_number"], "state": ack["ota_state"], "again": again}, failures


def load(folder):
    found = []
    for name in sorted(os.listdir(folder)):
        if name.endswith(".bin"):
            with open(os.path.join(folder, name), "rb") as fh:
                found.append(fh.read())
    return sorted(found, key=image_build)


def run(arm, args, started_at, ask=input, script=__file__, power=None):
    ack = arm.connect()
    arm.say(hat_link.describe_hello(ack))
    if ack["variant"] != G.VARIANT_BENCH:
        raise BenchStop("P7 runs on a bench image built with the session's bench key: flash build/bench first")
    if ack["torque_mask"]:
        raise BenchStop("the arm holds: put it down and let it go limp first; an update never runs under power")
    if ack["ota_state"] == PENDING and Sender(arm).confirm() != "ok":
        raise BenchStop("the running image is on trial and cannot be confirmed")
    images, rng = load(args.images), random.Random(args.seed)
    power = power or Power(arm, ask, args.off, args.on)
    failures, known, done, ended = [], {"refused": set()}, 0, None
    summary = {"cuts": [], "failures": failures, "not_run": {}}
    for n in range(args.cuts):
        arm.say(f"cut {n + 1} of {args.cuts}")
        try:
            told, wrong = one_cut(arm, power, images, rng, known)
        except NotDone as exc:
            summary["not_run"][f"cut {n + 1}"] = str(exc)
            break
        except (KeyboardInterrupt, EOFError) as exc:     # an hour and more by hand: what is done is kept
            ended = exc
            summary["not_run"][f"cut {n + 1}"] = "the operator ended the program"
            break
        summary["cuts"].append(told)
        failures += [f"cut {n + 1}: {text}" for text in wrong]
        done += 1
        if arm.hello is None or any("DOES NOT ANSWER" in text for text in wrong):
            break
    if ended is not None:
        summary["not_run"]["failing image"] = "the operator ended the program"
    elif args.fail_image:
        with open(args.fail_image, "rb") as fh:
            told, wrong = failing_image(arm, fh.read())
        summary["failing_image"] = told
        failures += wrong
    else:
        summary["not_run"]["failing image"] = "name it with --fail-image"
    chunks = [c["chunk_worst_ms"] for c in summary["cuts"] if c.get("chunk_worst_ms")]
    summary["chunk_worst_ms"] = max(chunks, default=None)
    longest = hat_update.longest_flash_us(arm.heard)
    if longest is None:
        summary["not_run"]["the flash's longest operation"] = "no cycle of the board was late: was a whole sector erased?"
    else:
        summary["longest_flash_operation_us"] = longest      # what CONFIG_ESP_TASK_WDT_TIMEOUT_S is judged by
    verdict = "fail" if failures else "pass" if done >= CUTS and not summary["not_run"] else "no_bar"
    columns = ("moment", "at_byte", "delay_s", "from", "to", "runs", "state")
    folder = hat_link.write_record(
        "P7", script, started_at=started_at, rig=hat_link.rig_from(args, ack), firmware=hat_link.firmware_of(ack, args.image_sha256),
        parameters={"cuts": args.cuts, "seed": args.seed, "relay": bool(args.off), "port": args.port}, summary=summary,
        proposed_bar={"cuts": CUTS, "chunk_ack_ms": hat_update.CHUNK_BAR_S * 1000, "bricked": 0}, verdict=verdict,
        raw_tables={"cuts": (["n", *columns], [[n + 1] + [c.get(k, "") for k in columns] for n, c in enumerate(summary["cuts"])])},
        notes=args.notes, records_dir=args.records_dir)
    arm.say(f"P7: verdict by script {verdict}" + "".join(f"\n  - {f}" for f in failures) + f"\nrecord: {folder}")
    if ended is not None:
        raise ended
    return verdict


def prepare(image, key, out, count):
    """Newer copies of ``image`` signed with the bench key; openssl alone gets the key's path."""
    with open(image, "rb") as fh:
        own = fh.read()
    os.makedirs(out, exist_ok=True)
    for build in range(image_build(own) + 1, image_build(own) + 1 + count):
        copy = os.path.join(out, f"b{build:05d}.bin")
        data = fwimage.changed(own, build=build)
        with open(copy, "wb") as fh:
            fh.write(data)
        done = subprocess.run(["openssl", "dgst", "-sha256", "-sign", key, copy], capture_output=True)  # noqa: S603, S607
        if done.returncode:
            os.unlink(copy)
            raise SystemExit("openssl could not sign with the bench key")
        with open(copy, "ab") as fh:
            fh.write(bytes(4) + hat_update.sig_der_to_raw.der_to_raw(done.stdout))
    print(f"{count} signed copies in {out}")


def main(argv=None, opener=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    if argv is None:
        argv = sys.argv[1:]
    if "--prepare" in argv:
        ap.add_argument("--prepare", action="store_true")
        ap.add_argument("--image", required=True, help="the unsigned bench image the board runs")
        ap.add_argument("--key", required=True, help="the session's bench key (never the release key)")
        ap.add_argument("--images", required=True, help="the folder for the signed copies")
        ap.add_argument("--count", type=int, default=COPIES)
        args = ap.parse_args(argv)
        prepare(args.image, args.key, args.images, args.count)
        return 0
    hat_arm.add_arguments(ap)
    ap.add_argument("--images", required=True, help="the folder --prepare filled")
    ap.add_argument("--fail-image", default=None, help="a signed image built with --fail-self-test, with a higher number than all others")
    ap.add_argument("--cuts", type=int, default=CUTS)
    ap.add_argument("--seed", type=int, default=random.SystemRandom().randrange(1 << 31))
    ap.add_argument("--off", default=None, help="a command that switches both supplies off (a relay)")
    ap.add_argument("--on", default=None, help="and on again")
    args = ap.parse_args(argv)
    if bool(args.off) != bool(args.on):
        ap.error("--off and --on go together")
    return hat_arm.main(run, args, "P7", __file__, {"cuts": args.cuts, "seed": args.seed}, opener)


if __name__ == "__main__":
    sys.exit(main())
