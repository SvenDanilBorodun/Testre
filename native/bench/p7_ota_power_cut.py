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

**Bar.** Never a board that does not answer; never an image we did not send; never a restart nobody ordered. After a cut the
board has to say that it was switched on, and an answer that stays away before the plug was pulled is the board's fault,
never the cut's. The last ``TRIALS`` cuts end one good image on trial, and it has to be taken after them all the same: a
pulled plug says nothing about an image. An older image and one with a wrong signature are refused; the image that fails
its self-test rolls back and is refused after ``TRIALS`` times. No chunk is answered later than the arm link waits. The arm stays limp throughout. The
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
from lib.hat_arm import G, BenchStop, NotDone, code_name  # noqa: E402
from lib.hat_update import RESTART_S, Sender, fwimage, image_build  # noqa: E402

CUTS = 50
COPIES = 25                          # newer images: every update that got through needs the next one
MOMENTS = (("transfer", 6), ("check", 2), ("first start", 2), ("confirm", 2))
BACK_S = 120.0                       # the operator plugs both back in
PENDING, ROLLED_BACK = G.OTA_STATE_PENDING_VERIFY, G.OTA_STATE_ROLLED_BACK
TRIALS = 3                           # core/dfu.h BP_DFU_TRIALS: so many an image has to end by itself to be refused for good
SUPPLY = (1, 9)                      # esp_reset_reason_t: switched on, or a supply that sagged while it was plugged in
ON_TRIAL = "on trial"
ORDER = 0x7FFF0000                   # the cmd_id of the command whose answer the cut may swallow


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


def by_itself(arm, where):
    """The board stopped answering and nobody had been told to pull a plug: what became of it. None: the plug came early."""
    before = arm.hello["boot_id"]
    try:
        ack = arm.connect(within_s=RESTART_S)
    except BenchStop as exc:
        try:
            arm.opener().close()
        except OSError:
            return None                             # the USB cable is out
        return f"THE BOARD DOES NOT ANSWER any more {where}, and nobody pulled a plug: {exc}"
    if ack["boot_id"] == before:
        return f"no answer {where}, and the board had not restarted"
    if ack["reset_reason"] in SUPPLY:
        return None
    return f"the board restarted itself {where}: {hat_update.reset_name(ack['reset_reason'])}"


def one_cut(arm, power, images, rng, moment=None):
    """(numbers, [failures]) of one update that loses its power, at ``moment`` or one that is drawn."""
    running = arm.hello["build_number"]
    data = next((d for d in images if image_build(d) > running), None)
    if data is None:
        raise NotDone("no newer image is left: --prepare more of them")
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
                raise NotDone("the board never lost its power: pull BOTH, the USB cable and the 12 V")
    boot = arm.hello["boot_id"]
    arm.disconnect()
    power.back()
    try:
        ack = arm.connect(within_s=BACK_S)
    except BenchStop as exc:
        return told, failures + [f"THE BOARD DOES NOT ANSWER after a cut in the {moment}: {exc}"]
    told.update(runs=ack["build_number"], state=ack["ota_state"], reset=ack["reset_reason"], **sender.times())
    if ack["boot_id"] == boot:
        failures.append("the board said nothing for a second and was never switched off")
    elif ack["reset_reason"] not in SUPPLY:
        failures.append(f"it does not come from the cut: {hat_update.reset_name(ack['reset_reason'])}")
    if ack["build_number"] not in (running, build):
        failures.append(f"build {ack['build_number']} runs, neither the old {running} nor the new {build}")
    if moment == ON_TRIAL and (ack["build_number"], ack["ota_state"]) != (running, ROLLED_BACK):
        failures.append(f"switched off on trial, build {ack['build_number']} runs (state {ack['ota_state']}), not {running} rolled back")
    if ack["ota_state"] == PENDING:
        got = Sender(arm).confirm()
        if got != "ok":
            failures.append(f"build {ack['build_number']} on trial was not confirmed: {got}")
    if ack["torque_mask"]:
        failures.append(f"the arm holds after the cut: torque {ack['torque_mask']:#x}")
    return told, failures


def taken_again(arm, images):
    """The good image whose trial was cut off ``TRIALS`` times: (numbers, [failures])."""
    running, sender = arm.hello["build_number"], Sender(arm)
    data = next((d for d in images if image_build(d) > running), None)
    if data is None:
        raise NotDone("no newer image is left: --prepare more of them")
    got = sender.install(data)
    if got == "ok":
        got = sender.confirm() if sender.restart()["build_number"] == image_build(data) else "not started"
    return {"answer": got}, [] if got == "ok" else [f"build {image_build(data)}, cut off {TRIALS} times on trial, was answered {got} afterwards"]


def refused_images(arm, images):
    """An image older than the running one, and a newer one with a wrong bit in its signature: (numbers, [failures])."""
    running, numbers, failures = arm.hello["build_number"], {}, []
    older = next((d for d in reversed(images) if image_build(d) < running), None)
    newer = next((d for d in images if image_build(d) > running), None)
    if older is None or newer is None:
        raise NotDone("an older or a newer image is missing: --prepare more of them")
    for name, data, want in (("an older image", older, "downgrade"),
                             ("a wrong signature", newer[:-1] + bytes([newer[-1] ^ 1]), "dfu_signature")):
        numbers[name] = got = Sender(arm).install(data)
        if got != want:
            failures.append(f"{name} (build {image_build(data)} on {running}) was answered {got}, not {want}")
    return numbers, failures


def failing_image(arm, data):
    """The image that refuses itself: rolled back at its first start, taken again, and refused after ``TRIALS`` times."""
    before, sender = arm.hello["build_number"], Sender(arm)
    if image_build(data) <= before:
        raise NotDone(f"the failing image is build {image_build(data)}, the board runs {before}: build it with a higher number")
    told, failures = {"after": [], "again": None}, []
    for n in range(1, TRIALS + 1):
        got = sender.install(data)
        if got != "ok":
            return dict(told, install=got), [*failures, f"the failing image was not taken the {n}. time: {got}"]
        ack = sender.restart()
        told["after"].append([ack["build_number"], ack["ota_state"], ack["reset_reason"]])
        if (ack["build_number"], ack["ota_state"]) != (before, ROLLED_BACK):
            failures.append(f"after its first start build {ack['build_number']} runs (state {ack['ota_state']}), not {before} rolled back")
            return told, failures
    again = sender.begin(data)
    if again == "ok":                               # a bench image is judged by its first chunk
        again = sender.data(data)
    if again != "dfu_rejected":
        failures.append(f"offered again after {TRIALS} failures it was answered {again}, not dfu_rejected")
    return dict(told, again=again), failures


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
    failures, done, ended = [], 0, None
    summary = {"cuts": [], "failures": failures, "not_run": {}}
    for n in range(args.cuts):
        arm.say(f"cut {n + 1} of {args.cuts}")
        try:
            told, wrong = one_cut(arm, power, images, rng, ON_TRIAL if args.cuts - n <= TRIALS < args.cuts else None)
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
    after = [("a good image after its cuts", lambda: taken_again(arm, images)), ("refused images", lambda: refused_images(arm, images))]
    if args.fail_image:
        with open(args.fail_image, "rb") as fh:
            failing = fh.read()
        after.append(("failing image", lambda: failing_image(arm, failing)))
    else:
        summary["not_run"]["failing image"] = "name it with --fail-image"
    for name, stage in after:
        if ended is not None or any("DOES NOT ANSWER" in text for text in failures):
            summary["not_run"][name] = "the operator ended the program" if ended is not None else "the board does not answer"
            continue
        try:
            summary[name], wrong = stage()
        except NotDone as exc:
            summary["not_run"][name] = str(exc)
        except (OSError, BenchStop) as exc:
            failures.append(f"{name}: {by_itself(arm, 'in this part') or exc}")
        else:
            failures += wrong
    chunks = [c["chunk_worst_ms"] for c in summary["cuts"] if c.get("chunk_worst_ms")]
    summary["chunk_worst_ms"] = max(chunks, default=None)
    longest = hat_update.longest_flash_us(arm.heard)
    if longest is None:
        summary["not_run"]["the flash's longest operation"] = "no cycle of the board was late: was a whole sector erased?"
    else:
        summary["longest_flash_operation_us"] = longest      # what CONFIG_ESP_TASK_WDT_TIMEOUT_S is judged by
    verdict = "fail" if failures else "pass" if done >= CUTS and not summary["not_run"] else "no_bar"
    columns = ("moment", "at_byte", "delay_s", "from", "to", "runs", "state", "reset")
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
