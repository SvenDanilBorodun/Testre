# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The one firmware image the app carries (spec C, C7-01; spec B §8.11).

    <staged python> -I fetch_firmware.py --stage <dir> --channel <owner/name> [--file <image>]
    <python> -I fetch_firmware.py --allowlist [--check]

``firmware.pin`` holds ``none`` or the number of a build. A number names ``native/firmware/releases/<number>/SIGNED-MANIFEST.json``,
which the owner's signing wrote and this repository keeps; the image itself is a file of the release channel, where the owner
laid it by hand. Whether a file is that image is for spec B's ``fwcheck`` alone to say. ``--file`` takes it from this computer
instead, for a build of a developer; it is judged the same.

``--allowlist`` writes ``edubotics_station/firmware_allowlist.py`` out of the same manifest, or compares: the app updates a board with
nothing else. Exit codes: 0 done, or there is nothing to carry; 1 refused (the reason on stderr)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
import urllib.request

PACKAGING = Path(__file__).resolve().parent
NATIVE = PACKAGING.parent
sys.path.insert(0, str(NATIVE / "protocol"))
from edubotics_boardproto import _generated, fwcheck  # noqa: E402

PIN = PACKAGING / "firmware.pin"
RELEASES = NATIVE / "firmware" / "releases"
RELEASE_KEY = NATIVE / "firmware" / "keys" / "release_pub.pem"
ALLOWLIST = NATIVE / "engine" / "edubotics_station" / "firmware_allowlist.py"
FOLDER = "firmware"
DOWNLOAD_S = 120
TEXT = '''# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The one firmware this app may give a board (spec C, C7-01). Made by native/packaging/fetch_firmware.py out of the manifest
firmware.pin names: never edit it."""

FIRMWARE = {}
'''


class Refused(Exception):
    """This is not the firmware the pin names."""


def pinned() -> int | None:
    text = PIN.read_text("ascii").strip()
    if text != "none" and not re.fullmatch("[1-9][0-9]*", text):
        raise Refused(f"firmware.pin holds {text!r}: it is none or the number of a build")
    return None if text == "none" else int(text)


def manifest(build: int) -> dict:
    path = RELEASES / str(build) / "SIGNED-MANIFEST.json"
    if not path.is_file():
        raise Refused(f"firmware.pin names build {build}, and {path.relative_to(NATIVE.parent).as_posix()} is not there")
    return json.loads(path.read_text("utf-8"))


def fetch(build: int, channel: str, file: Path | None, stage: Path) -> Path:
    said = manifest(build)
    if said.get("build_number") != build:
        raise Refused(f"the manifest of build {build} says it is build {said.get('build_number')!r}")
    if file is None:
        if not re.fullmatch(r"[\w.-]+/[\w.-]+", channel):
            raise Refused(f"{channel!r} is no release channel")
        # Both names are held to the build's number by fwcheck; they are looked at before they become an address.
        if (said["release_tag"], said["asset_name"]) != (fwcheck.release_tag(build), fwcheck.asset_name(build)):
            raise Refused(f"the manifest of build {build} names another file: {said['release_tag']!r}, {said['asset_name']!r}")
        with urllib.request.urlopen(f"https://github.com/{channel}/releases/download/{said['release_tag']}/{said['asset_name']}",
                                    timeout=DOWNLOAD_S) as answer:
            image = answer.read()
    else:
        image = file.read_bytes()
    fwcheck.verify_signed_image(image, said, RELEASE_KEY.read_bytes(), protocol=_generated.BP_PROTOCOL_VERSION)
    target = stage / FOLDER / fwcheck.asset_name(build)
    target.parent.mkdir()
    target.write_bytes(image)
    return target


def allowlist() -> str:
    build = pinned()
    if build is None:
        return TEXT.format(None)
    said = manifest(build)
    entry = {"build_number": build, "signed_sha256": said["signed_sha256"], "protocol": said["protocol"], "file": said["asset_name"]}
    return TEXT.format(json.dumps(entry))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--stage", type=Path)
    parser.add_argument("--channel", default="")
    parser.add_argument("--file", type=Path, help="the signed image, when it is on this computer")
    parser.add_argument("--allowlist", action="store_true")
    parser.add_argument("--check", action="store_true", help="with --allowlist: only compare")
    args = parser.parse_args(argv)
    if (args.stage is None) != args.allowlist or args.check and not args.allowlist:
        parser.error("either --stage, or --allowlist")
    try:
        if args.allowlist and not args.check:
            ALLOWLIST.write_text(allowlist(), encoding="utf-8", newline="\n")
        elif ALLOWLIST.read_text("utf-8") != allowlist():
            raise Refused("firmware_allowlist.py is not what firmware.pin says: fetch_firmware.py --allowlist")
        elif not args.allowlist and (build := pinned()) is not None:
            print(f"fetch_firmware: {fetch(build, args.channel, args.file, args.stage)}")
    except (Refused, OSError, ValueError, KeyError) as error:            # fwcheck's NotTheImage is a ValueError
        print(f"fetch_firmware: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
