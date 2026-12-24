# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Puts one of the bench's images on the HAT and proves that it is the one that runs (spec B, B17).

    python native/bench/flash_image.py bench-50 --port COM5            (--erase the first time a HAT is flashed)

The images lie in ``native/bench/images/<name>/`` (``images.sh`` builds them). Before anything is written every file is held
against its build's own hashes, and the arm must be limp: while the chip is written nobody speaks to the servos. Afterwards the
board is asked for its version. SW1 stands in the ESP32 position, the USB cable in the HAT's ESP32 socket.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from lib import hat_link  # noqa: E402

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
        return arm.connect(within_s=within_s, beating=False)
    except (hat_arm.BenchStop, RuntimeError, OSError):
        return None
    finally:
        arm.torque_mask = 0           # nothing was commanded here: closing the port says and does nothing
        arm.disconnect()


def flash(name, port, *, erase=False, images=IMAGES, opener=None, runner=subprocess.run, say=print):
    """Flashes ``name`` and returns the version that answers afterwards."""
    files_of(name, images)
    about = manifest(name, images)
    opener = opener or (lambda: hat_link.open_port(port, timeout=0.05))
    before = asked(opener, 2.0)
    if before is not None:
        if before["torque_mask"]:
            raise Stop("the arm is under power: let it go limp and lay it down before the board is flashed")
        if before["fw_version"] == about["fw_version"] and not erase:
            say(f"{about['fw_version']} is on the board already")
            return before["fw_version"]
    esptool = [sys.executable, "-m", "esptool", "--chip", "esp32", "--port", port]
    steps = ([esptool + ["erase-flash"]] if erase else []) + \
        [esptool + ["--baud", "460800", "--before", "default-reset", "--after", "hard-reset", "write-flash", "@flash_args"]]
    for command in steps:
        done = runner(command, cwd=os.path.join(images, name), timeout=FLASH_TIMEOUT_S)
        if done.returncode != 0:
            raise Stop("esptool failed (its words are above). Is SW1 in the ESP32 position, is this the ESP32 socket's port, and does no "
                       "other program hold it? If it goes on: hold BOOT, tap RESET, let BOOT go, and flash again")
    after = asked(opener)
    if after is None:
        raise Stop("the board does not answer after the flash: press RESET once and run this again")
    if after["fw_version"] != about["fw_version"]:
        raise Stop(f"the board runs {after['fw_version']}, {about['fw_version']} was flashed")
    say(f"{after['fw_version']} runs on the board")
    return after["fw_version"]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("image", help="diag, prod, bench-50, bench-150, bench-0, bench-254 or bench-254t")
    ap.add_argument("--port", required=True, help="the HAT's ESP32 port (Windows: COMn)")
    ap.add_argument("--erase", action="store_true", help="erase the whole chip first: once, on a new HAT")
    ap.add_argument("--images", default=IMAGES)
    args = ap.parse_args(argv)
    try:
        flash(args.image, args.port, erase=args.erase, images=args.images)
    except (Stop, subprocess.TimeoutExpired) as exc:
        print(f"STOPPED: {exc}")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
