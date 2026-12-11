# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The policy and the record of ``sign_release.sh`` (spec B, B03; D-B19). Stdlib only; never sees a key.

``check``: before anything is signed, the image and the ``BUILD-MANIFEST.json`` and
``verification_pub.pem`` build.sh left beside it must agree (the image's sha256; the public key
named by the manifest, whose raw X‖Y the image carries exactly once), a scratch-key build is
refused, and the bench channel signs only bench images built with a bench key — never with the
release key's public half (the release key signs only pilots, B10). Writes that public key (the
one the signature is then verified against) to ``--pub-out``.

``record``: the signed file must be the unsigned image plus espsecure's 68-byte V1 block (a
little-endian u32 0 and the 64-byte r‖s); writes ``SIGNED-MANIFEST.json``.

Exit 3 is a policy refusal (nothing signed), 1 anything else.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import fwbuild  # noqa: E402

SIGNATURE_BLOCK = 68  # espsecure V1: u32 version 0 + r‖s


class Refused(Exception):
    """A policy refusal: nothing is signed (exit 3)."""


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


def check(channel, image_path, release_pub_path=None):
    """The image's own public key (PEM bytes) when every policy holds; Refused otherwise."""
    if channel != "bench":
        raise Refused(f"channel {channel!r}: this script signs bench images only (the pilot channel is B10's)")
    manifest = load_manifest(image_path)
    with open(image_path, "rb") as fh:
        image = fh.read()
    if hashlib.sha256(image).hexdigest() != manifest["app_sha256"]:
        raise Refused("the image is not the one its BUILD-MANIFEST.json describes")
    if manifest["key_kind"] == "scratch":
        raise Refused("a scratch-key build: its key has no private half, nothing can verify its signature")
    if manifest["variant"] != "bench":
        raise Refused(f"a {manifest['variant']} image: the bench channel signs bench images only")
    if manifest["key_kind"] != "bench":
        raise Refused(f"key kind {manifest['key_kind']}: the bench channel signs with a bench key only")
    if release_pub_path and os.path.isfile(release_pub_path):
        with open(release_pub_path, "rb") as fh:
            if fwbuild.key_fingerprint(fh.read()) == manifest["key"]:
                raise Refused("the image carries the release key: the release key signs only pilots (B10)")
    return compiled_public_key(image_path, image, manifest["key"])


def record(channel, image_path, signed_path, out_path):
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
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=2, sort_keys=True)
        fh.write("\n")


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
    c = sub.add_parser("check")
    c.add_argument("--channel", required=True)
    c.add_argument("--image", required=True)
    c.add_argument("--release-pub")
    c.add_argument("--pub-out", required=True)
    r = sub.add_parser("record")
    r.add_argument("--channel", required=True)
    r.add_argument("--image", required=True)
    r.add_argument("--signed", required=True)
    r.add_argument("--out", required=True)
    layout = sub.add_parser("layout")
    layout.add_argument("--data", required=True)
    layout.add_argument("--signed", required=True)
    args = ap.parse_args(argv)
    try:
        if args.cmd == "check":
            pem = check(args.channel, args.image, args.release_pub)
            with open(args.pub_out, "wb") as fh:
                fh.write(pem)
        elif args.cmd == "record":
            record(args.channel, args.image, args.signed, args.out)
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
