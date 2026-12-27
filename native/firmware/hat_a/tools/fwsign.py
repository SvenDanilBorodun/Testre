# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The policy and the record of ``sign_release.sh`` (spec B, B03, B10; D-B19). Stdlib only; never sees a key.

``take``: copies the image and the two files build.sh left beside it into the script's own folder. Everything below, the
signature included, is of that copy.

``check``: before anything is signed, the image and the ``BUILD-MANIFEST.json`` and
``verification_pub.pem`` build.sh left beside it must agree (the image's sha256; the public key
named by the manifest, whose raw X‖Y the image carries exactly once), a scratch-key build is
refused, and the bench channel signs only bench images built with a bench key — never with the
release key's public half. The pilot channel signs only a prod image that carries the two committed
public keys, passed every check of build.sh and is newer than every firmware released before, by no more
than ``MAX_JUMP``, and than the one any kit was set up with; built from the very commit this checkout stands on, with nothing under native/ changed,
hidden or linked from outside (``committed_state``), so that whatever is read here can be looked up later; and
only while ``pilot_gate.py`` has nothing left. Writes the image's public
key (the one the signature is then verified against) to ``--pub-out``.

``record``: the signed file must be the unsigned image plus espsecure's 68-byte V1 block (a
little-endian u32 0 and the 64-byte r‖s); writes ``SIGNED-MANIFEST.json``. For the pilot channel that is
``native/firmware/releases/<n>/SIGNED-MANIFEST.json`` with exactly spec B §8.11's keys, and the signed file
goes to ``build/release/<asset_name>`` first: a manifest without its file never exists.

``upload``: the owner's one command for the release channel; ``--done`` deletes the kept file.

Exit 3 is a policy refusal (nothing signed), 1 anything else.
"""

from __future__ import annotations

import argparse
import glob
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import fwbuild  # noqa: E402
import pilot_gate  # noqa: E402

SIGNATURE_BLOCK = 68  # espsecure V1: u32 version 0 + r‖s
DESC_AT = 288         # bp_image_desc_t
FIRMWARE = os.path.join(pilot_gate.ROOT, "native", "firmware")
RELEASES = os.path.join(FIRMWARE, "releases")
KEPT = os.path.join(FIRMWARE, "hat_a", "build", "release")
# Every check of build.sh; "not_checked" is no pass.
CHECKS = {"repro": "identical", "map_check": "pass", "config_check": "pass", "key_check": "pass", "qemu_vectors": "pass",
          "qemu_board": "pass"}


BESIDE = ("BUILD-MANIFEST.json", "verification_pub.pem")
# A board never goes back to a lower number (core/dfu.h): one slip of the finger here would lock every arm out of every later
# update. The first pilot counts from 0.
MAX_JUMP = 100
# Where what is read may not be there for this checkout alone, not even as a file git was told to ignore.
READ_BY_THE_GATE = ("native/bench", "native/protocol", "native/firmware/keys", "native/firmware/releases")


class Refused(Exception):
    """A policy refusal: nothing is signed (exit 3)."""


def take(image_path, folder):
    """The image, its manifest and its public key, each read once."""
    source = os.path.dirname(os.path.abspath(image_path))
    for name in (os.path.basename(image_path), *BESIDE):
        if os.path.isfile(os.path.join(source, name)):         # what is missing the check names
            shutil.copyfile(os.path.join(source, name), os.path.join(folder, name))


def git(*args):
    done = subprocess.run(["git", "-C", pilot_gate.ROOT, *args], capture_output=True, text=True)  # noqa: S603, S607
    if done.returncode:
        raise Refused(f"git {args[0]} failed: {done.stderr.strip()}")
    return done.stdout


def committed_state(commit):
    """native/ in this checkout is, file for file, the commit the image was built from."""
    head = git("rev-parse", "HEAD").strip()
    if head != commit:
        raise Refused(f"the image was built from {commit[:12]}, this checkout stands on {head[:12]}: sign from the commit it was built from")
    changed = git("status", "--porcelain", "--untracked-files=all", "--", "native").splitlines()
    ignored = git("ls-files", "--others", "--ignored", "--exclude-standard", "--", *READ_BY_THE_GATE).splitlines()
    changed += [f"ignored by git: {name}" for name in ignored if "__pycache__" not in name and not name.endswith(".DS_Store")]
    changed += [f"git was told not to look at it: {line[2:]}" for line in git("ls-files", "-v", "--", "native").splitlines() if line[0] != "H"]
    top = os.path.realpath(pilot_gate.ROOT) + os.sep
    changed += [f"a link out of the checkout: {name}" for name in git("ls-files", "--", "native").splitlines()
                if not os.path.realpath(os.path.join(pilot_gate.ROOT, name)).startswith(top)]
    if changed:
        raise Refused("native/ is not as it was committed:\n  " + "\n  ".join(changed))


def load_manifest(image_path):
    path = os.path.join(os.path.dirname(os.path.abspath(image_path)), "BUILD-MANIFEST.json")
    if not os.path.isfile(path):
        raise Refused("no BUILD-MANIFEST.json beside the image: sign only what build.sh built")
    with open(path, encoding="utf-8") as fh:
        try:
            manifest = json.load(fh)
        except ValueError as exc:
            raise Refused(f"BUILD-MANIFEST.json does not parse: {exc}") from None
    for key in ("variant", "app_sha256", "build_number", "commit", "key", "key_kind"):
        if key not in manifest:
            raise Refused(f"BUILD-MANIFEST.json has no {key}")
    return manifest


def compiled_public_key(image_path: str, image: bytes, fingerprint: str) -> bytes:
    """The public key build.sh compiled into the image: its PEM beside the image, named by the
    manifest's fingerprint, and its raw X‖Y inside the image exactly once."""
    path = os.path.join(os.path.dirname(os.path.abspath(image_path)), "verification_pub.pem")
    if not os.path.isfile(path):
        raise Refused("no verification_pub.pem beside the image: sign only what build.sh built")
    with open(path, "rb") as fh:
        pem = fh.read()
    try:
        if fwbuild.key_fingerprint(pem) != fingerprint:
            raise Refused("verification_pub.pem is not the key the BUILD-MANIFEST.json names")
        raw = fwbuild.key_raw(pem)
    except ValueError as exc:
        raise Refused(f"verification_pub.pem: {exc}") from None
    if image.count(raw) != 1:
        raise Refused("the image does not carry the public key its BUILD-MANIFEST.json names")
    return pem


def released(folder=RELEASES):
    """The build numbers of every firmware signed before."""
    names = os.listdir(folder) if os.path.isdir(folder) else []
    if not all(re.fullmatch(r"[1-9][0-9]*", name) for name in names):
        raise Refused(f"{folder} holds something else than build numbers: {sorted(names)}")
    return sorted(map(int, names))


def released_anywhere():
    """And those on any other branch or in any other worktree of this repository. Another clone is not seen; there the
    release channel refuses the second upload, for the tag exists."""
    found = set(released())
    for line in git("worktree", "list", "--porcelain").splitlines():
        if line.startswith("worktree "):
            found |= set(released(os.path.join(line[len("worktree "):], "native", "firmware", "releases")))
    for name in git("log", "--all", "--format=", "--name-only", "--", "native/firmware/releases").splitlines():
        number = re.match(r"native/firmware/releases/([1-9][0-9]*)/", name)
        if number:
            found.add(int(number[1]))
    return sorted(found)


def newest_kit():
    """The highest build number a kit was set up with (its KIT-ASSEMBLY record, ``native/bench/KIT-ASSEMBLY.md``)."""
    found = [0]
    for path in glob.glob(os.path.join(pilot_gate.ROOT, "native", "bench", "records", "*", "KIT-ASSEMBLY-*", "record.json")):
        with open(path, encoding="utf-8") as fh:
            found.append(json.load(fh)["firmware"]["build_number"])
    return max(found)


def committed_key(name):
    path = os.path.join(FIRMWARE, "keys", name)
    if not os.path.isfile(path):
        raise Refused(f"native/firmware/keys/{name} is not committed (OWNER-KEYS)")
    with open(path, "rb") as fh:
        return fwbuild.key_fingerprint(fh.read())


def check_pilot(manifest, image):
    """The pilot's own policy: which image a school may get, then whether any may (pilot_gate)."""
    if manifest["variant"] != "prod":
        raise Refused(f"a {manifest['variant']} image: the pilot channel signs prod images only")
    if manifest["key_kind"] != "release":
        raise Refused(f"key kind {manifest['key_kind']}: a pilot carries the committed release key")
    for field, name in (("key", "release_pub.pem"), ("authority_key", "provision_authority_pub.pem")):
        if manifest.get(field) != committed_key(name):
            raise Refused(f"the image was not built with the committed {name}")
    for name, want in CHECKS.items():
        if manifest.get(name) != want:
            raise Refused(f"{name}: {manifest.get(name)!r}, not {want!r}: build with every check")
    if not re.fullmatch(r"[0-9a-f]{40}", manifest["commit"]):
        raise Refused(f"commit {manifest['commit']!r}: a pilot is built from a committed state")
    build, before = manifest["build_number"], released_anywhere()
    if type(build) is not int or build <= max(before, default=0):
        raise Refused(f"build {build!r} is not newer than every firmware released before ({before})")
    kit = newest_kit()
    if build <= kit:
        raise Refused(f"build {build} is not newer than the firmware a kit was set up with (b{kit}): that kit would refuse it")
    if build > max(before, default=0) + MAX_JUMP:
        raise Refused(f"build {build} is more than {MAX_JUMP} above the last one ({max(before, default=0)}): is that a slip? No board "
                      "that takes it goes back to a lower number")
    committed_state(manifest["commit"])
    if int.from_bytes(image[DESC_AT + 4:DESC_AT + 8], "little") != build:
        raise Refused("the image carries another build number than its BUILD-MANIFEST.json")
    left = pilot_gate.problems()
    if left:
        raise Refused("no firmware may reach a school yet:\n  " + "\n  ".join(left))


def check(channel, image_path, release_pub_path=None):
    """The image's own public key (PEM bytes) when every policy holds; Refused otherwise."""
    if channel not in ("bench", "pilot"):
        raise Refused(f"channel {channel!r}: bench or pilot")
    manifest = load_manifest(image_path)
    with open(image_path, "rb") as fh:
        image = fh.read()
    if hashlib.sha256(image).hexdigest() != manifest["app_sha256"]:
        raise Refused("the image is not the one its BUILD-MANIFEST.json describes")
    if manifest["key_kind"] == "scratch":
        raise Refused("a scratch-key build: its key has no private half, nothing can verify its signature")
    if channel == "pilot":
        check_pilot(manifest, image)
        return compiled_public_key(image_path, image, manifest["key"])
    if manifest["variant"] != "bench":
        raise Refused(f"a {manifest['variant']} image: the bench channel signs bench images only")
    if manifest["key_kind"] != "bench":
        raise Refused(f"key kind {manifest['key_kind']}: the bench channel signs with a bench key only")
    if release_pub_path and os.path.isfile(release_pub_path):
        with open(release_pub_path, "rb") as fh:
            if fwbuild.key_fingerprint(fh.read()) == manifest["key"]:
                raise Refused("the image carries the release key: the release key signs only pilots (B10)")
    return compiled_public_key(image_path, image, manifest["key"])


def record(channel, image_path, signed_path, out_path=None):
    """Writes the manifest; the pilot channel's keeps the signed file under build/release/ too. Returns the file kept."""
    manifest = load_manifest(image_path)
    with open(image_path, "rb") as fh:
        unsigned = fh.read()
    with open(signed_path, "rb") as fh:
        signed = fh.read()
    if len(signed) != len(unsigned) + SIGNATURE_BLOCK or signed[:len(unsigned)] != unsigned:
        raise ValueError("the signed file is not the image plus one 68-byte signature block")
    if signed[len(unsigned):len(unsigned) + 4] != b"\0\0\0\0":
        raise ValueError("the signature block's version word is not 0")
    doc = {
        "schema": "edubotics-firmware-manifest/1",
        "board": "hat_a",
        "variant": manifest["variant"],
        "channel": channel,
        "build_number": manifest["build_number"],
        "fw_version": manifest.get("fw_version", ""),
        "commit": manifest["commit"],
        "unsigned_sha256": hashlib.sha256(unsigned).hexdigest(),
        "signed_sha256": hashlib.sha256(signed).hexdigest(),
        "signed_size": len(signed),
        "signature_scheme": "esp-ecdsa-p256-v1",
        "key_sha256": manifest["key"],
    }
    kept = signed_path
    if channel == "pilot":
        build = doc["build_number"]
        doc.update(protocol=unsigned[DESC_AT + 11], release_tag=tag(build), asset_name=asset(build))
        kept, out_path = os.path.join(KEPT, asset(build)), os.path.join(RELEASES, str(build), "SIGNED-MANIFEST.json")
        os.makedirs(KEPT, exist_ok=True)
        with open(kept, "xb") as fh:
            fh.write(signed)
        os.makedirs(os.path.dirname(out_path))
    with open(out_path, "x", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=2, sort_keys=True)
        fh.write("\n")
    return kept


def tag(build):
    return f"hat-a-fw-b{build}"


def asset(build):
    return f"edubotics-hat_a-prod-b{build}.bin"


def upload(build, done):
    """The owner's upload command for a signed pilot; ``done``: he has uploaded it, the kept file goes."""
    if build not in released():
        raise Refused(f"build {build} was never signed for the pilot channel")
    path = os.path.join(KEPT, asset(build))
    if not os.path.isfile(path):
        raise Refused(f"{path} is gone: only that file has the signature the manifest names")
    with open(os.path.join(RELEASES, str(build), "SIGNED-MANIFEST.json"), encoding="utf-8") as fh, open(path, "rb") as signed:
        if hashlib.sha256(signed.read()).hexdigest() != json.load(fh)["signed_sha256"]:
            raise Refused(f"{path} is not the file its SIGNED-MANIFEST.json names")
    if done:
        os.remove(path)
        print(f"removed {path}")
        return
    print(f'gh release create {tag(build)} --repo "${{RELEASES_REPO:?the public release channel, owner/name}}" '
          f'--latest=false --title "HAT (A) firmware b{build}" "{path}"')


def check_layout(data_path, signed_path):
    """The self-test: espsecure appended exactly the V1 block to the data."""
    with open(data_path, "rb") as fh:
        data = fh.read()
    with open(signed_path, "rb") as fh:
        signed = fh.read()
    block = signed[len(data):]
    if len(block) != SIGNATURE_BLOCK or signed[:len(data)] != data or block[:4] != bytes(4):
        raise ValueError("the signed file is not the data plus a V1 block (u32 0, r‖s)")


def main(argv=None):
    ap = argparse.ArgumentParser(description="sign_release.sh's policy and record (never sees a key)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    k = sub.add_parser("take")
    k.add_argument("--image", required=True)
    k.add_argument("--out", required=True)
    c = sub.add_parser("check")
    c.add_argument("--channel", required=True)
    c.add_argument("--image", required=True)
    c.add_argument("--release-pub")
    c.add_argument("--pub-out", required=True)
    r = sub.add_parser("record")
    r.add_argument("--channel", required=True)
    r.add_argument("--image", required=True)
    r.add_argument("--signed", required=True)
    r.add_argument("--out")
    u = sub.add_parser("upload")
    u.add_argument("--build", type=int, required=True)
    u.add_argument("--done", action="store_true")
    layout = sub.add_parser("layout")
    layout.add_argument("--data", required=True)
    layout.add_argument("--signed", required=True)
    args = ap.parse_args(argv)
    try:
        if args.cmd == "take":
            take(args.image, args.out)
        elif args.cmd == "check":
            pem = check(args.channel, args.image, args.release_pub)
            with open(args.pub_out, "wb") as fh:
                fh.write(pem)
        elif args.cmd == "record":
            print(record(args.channel, args.image, args.signed, args.out))
        elif args.cmd == "upload":
            upload(args.build, args.done)
        else:
            check_layout(args.data, args.signed)
    except Refused as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 3
    except (OSError, ValueError) as exc:
        print(f"failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
