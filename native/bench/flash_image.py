# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Puts one of the bench's images on the HAT and proves that it is the one that runs (spec B, B17).

    python native/bench/flash_image.py bench-50 --port COM5            (--erase the first time a HAT is flashed)

The images lie in ``native/bench/images/<name>/`` (``images.sh`` builds them). Before anything is written every file is held
against its build's own hashes, and the arm must be limp: while the chip is written nobody speaks to the servos. Afterwards the
board is asked for its version and its commit. A board that names this very build already is not believed: the chip is read back and
compared with the files (esptool's ``verify-flash``), and written unless every byte is the same; a rebuilt image has the same version, and
one built from changed files the same commit. SW1 stands in the ESP32 position, the USB cable in the HAT's ESP32 socket.

``--kit``: the board belongs to a kit that goes to a school (``KIT-ASSEMBLY.md``), and only an image that can be updated there goes
onto it (``not_for_a_kit``). The bench's own arm is flashed without it.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from lib import bench_bus, hat_link  # noqa: E402

IMAGES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "images")
MANIFEST = "BUILD-MANIFEST.json"
HASHES = ("app_sha256", "bootloader_sha256", "partition_table_sha256")
FLASH_TIMEOUT_S = 300
ANSWERS_WITHIN_S = 15.0


class Stop(RuntimeError):
    """The sentence the operator reads."""


def manifest(name, images=IMAGES):
    path = os.path.join(images, name, MANIFEST)
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError) as exc:
        there = sorted(os.listdir(images)) if os.path.isdir(images) else []
        raise Stop(f"no image „{name}“ in {images} ({exc}). There: {', '.join(there) or 'nothing'}. native/bench/images.sh builds them "
                   "on the Docker machine") from exc


def not_for_a_kit(about):
    """Why the build of the manifest ``about`` stays off a kit that goes to a school; None when it may go."""
    fine = "Nothing is wrong with the board. "
    if about.get("variant") != "prod":
        return f"{fine}This is a {about.get('variant')} image, a kit gets „prod“"
    if about.get("key_kind") != "release":
        return (f"{fine}This image was built without the owner's keys (key_kind {about.get('key_kind')}): a kit with it would take no update, and no "
                "servo of it could be swapped, until somebody flashes it again. What is missing are the two PUBLIC keys, release_pub.pem and "
                "provision_authority_pub.pem in native/firmware/keys (native/KEYS.md says how they are made). Then: native/bench/images.sh prod, and "
                "copy the folder again. The bench's own arm may run this image: flash it without --kit")
    left = [f"{name} {about.get(name)}" for name, want in (("repro", "identical"), ("map_check", "pass"), ("key_check", "pass")) if about.get(name) != want]
    if left or not re.fullmatch("[0-9a-f]{40}", str(about.get("commit"))):
        return (f"{fine}This image is no known build ({', '.join(left) or 'it was built from changed files'}): commit, then native/bench/images.sh prod, and "
                "copy the folder again")
    return None


def files_of(name, images=IMAGES):
    """The files ``flash_args`` writes; ``Stop`` when one is missing, or is not what the build made."""
    folder, about = os.path.join(images, name), manifest(name, images)
    try:
        with open(os.path.join(folder, "flash_args"), encoding="utf-8") as fh:
            words = fh.read().split()
        files = [w for w in words if w.endswith(".bin")]
        seen = set()
        for path in files:
            with open(os.path.join(folder, *path.split("/")), "rb") as fh:
                seen.add(hashlib.sha256(fh.read()).hexdigest())
    except OSError as exc:
        raise Stop(f"the image „{name}“ is not whole: {exc}. Copy its folder again") from exc
    wrong = [key for key in HASHES if about[key] not in seen]
    if wrong:
        raise Stop(f"the image „{name}“ is damaged ({', '.join(wrong)} do not match its files). Copy its folder again")
    return files


def asked(opener, within_s=ANSWERS_WITHIN_S):
    """The board's HELLO_ACK, or None when nothing answers."""
    from lib import hat_arm  # noqa: PLC0415
    arm = hat_arm.HatArm(opener, say=lambda _text: None)
    try:
        ack = arm.connect(within_s=within_s, beating=False)
        seen = arm.seen()
        return dict(ack, on=() if seen is None else seen.on)
    except (hat_arm.BenchStop, RuntimeError, OSError):
        return None
    finally:
        arm.torque_mask = 0           # nothing was commanded here: closing the port says and does nothing
        arm.disconnect()


def flash(name, port, *, erase=False, kit=False, images=IMAGES, opener=None, runner=subprocess.run, say=print):
    """Brings ``name`` onto the board, by reading it back or by writing it, and returns the version that answers afterwards."""
    files_of(name, images)
    about = manifest(name, images)
    if kit and (why := not_for_a_kit(about)):
        raise Stop(why)
    opener = opener or (lambda: hat_link.open_port(port, timeout=0.05))
    before = asked(opener, 2.0)
    if before is not None:
        if before["torque_mask"] or before.get("on"):
            raise Stop("the arm is under power: let it go limp and lay it down before the board is flashed")
    esptool = [sys.executable, "-m", "esptool", "--chip", "esp32", "--port", port]
    if before is not None and not erase and not other_build(before, about):
        say(f"the board says {about['fw_version']}: its chip is read back")
        done = runner(esptool + ["--baud", "460800", "--before", "default-reset", "--after", "hard-reset", "verify-flash", "@flash_args"],
                      cwd=os.path.join(images, name), timeout=FLASH_TIMEOUT_S)
        if done.returncode == 0:
            return answered(opener, about, say, "is on the board, every byte of it")
        say("the chip does not hold this build: it is written")
    steps = ([esptool + ["erase-flash"]] if erase else []) + \
        [esptool + ["--baud", "460800", "--before", "default-reset", "--after", "hard-reset", "write-flash", "@flash_args"]]
    for command in steps:
        try:
            done = runner(command, cwd=os.path.join(images, name), timeout=FLASH_TIMEOUT_S)
        except (KeyboardInterrupt, subprocess.TimeoutExpired):
            say("THE BOARD MAY HOLD HALF AN IMAGE: run this once more before anything else")
            raise
        if done.returncode != 0:
            raise Stop("esptool failed (its words are above). Is this the port of the ESP32 socket (the outer one, farther from the yellow plug), and "
                       "does no other program hold it? If it goes on: hold BOOT, tap EN, let BOOT go, and flash again")
    return answered(opener, about, say, "runs on the board")


def other_build(ack, about):
    """Why the board does not run the build of the manifest ``about``, by its own word; None when it names both the same."""
    commit = about.get("commit", "").removesuffix("-dirty")
    if ack["fw_version"] != about["fw_version"]:
        return f"the board runs {ack['fw_version']}, not {about['fw_version']}"
    if commit and bytes(ack["git_sha"]).hex() != commit:
        return f"the board runs a build of {bytes(ack['git_sha']).hex()[:12]}, not of {commit[:12]}"
    return None


def answered(opener, about, say, words):
    after = asked(opener)
    if after is None:
        raise Stop("the board does not answer afterwards: press RESET once and run this again")
    wrong = other_build(after, about)
    if wrong:
        raise Stop(wrong)
    say(f"{after['fw_version']} {words}")
    return after["fw_version"]


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("image", help="diag, prod, bench-50, bench-150, bench-0, bench-254 or bench-254t")
    ap.add_argument("--port", required=True, help="the HAT's ESP32 port (Windows: COMn)")
    ap.add_argument("--erase", action="store_true", help="erase the whole chip first: once, on a new HAT")
    ap.add_argument("--kit", action="store_true", help="this board goes to a school: only an image with the owner's keys")
    ap.add_argument("--images", default=IMAGES)
    return ap.parse_args(argv)


@bench_bus.says_why
def main(argv=None):
    args = parse_args(argv)
    try:
        flash(args.image, args.port, erase=args.erase, kit=args.kit, images=args.images)
    except (Stop, subprocess.TimeoutExpired) as exc:
        print(f"STOPPED: {exc}")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
