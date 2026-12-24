# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Is this file the signed firmware its SIGNED-MANIFEST.json names? (spec B §8.11, B10.)

The one implementation of that check: the installer's build asks it before it embeds an image (C7-01), and
``sign_release.sh`` before it writes the manifest. Stdlib and ``cryptography``; it imports nothing of the package, so it
also runs as a single file: ``python3 fwcheck.py <signed image> <SIGNED-MANIFEST.json> <release_pub.pem>``.
"""

from __future__ import annotations

import base64
import hashlib
import json
import struct
import sys

SCHEMA = "edubotics-firmware-manifest/1"
SCHEME = "esp-ecdsa-p256-v1"
KEYS = frozenset({"schema", "board", "variant", "channel", "build_number", "protocol", "fw_version", "commit",
                  "unsigned_sha256", "signed_sha256", "signed_size", "signature_scheme", "key_sha256", "release_tag",
                  "asset_name"})
BLOCK = 68                  # espsecure's version-1 block: u32 0, then r and s, 32 bytes each, big-endian
DESC_AT = 288               # bp_image_desc_t: magic, build number, variant, board, lowest and highest protocol
VARIANT_PROD, BOARD_HAT_A = 1, 1


class NotTheImage(ValueError):
    """The file, its manifest or its signature is not what a pilot firmware must be."""


def release_tag(build):
    return f"hat-a-fw-b{build}"


def asset_name(build):
    return f"edubotics-hat_a-prod-b{build}.bin"


def key_sha256(pem: bytes) -> str:
    """sha256 of the key's DER (SubjectPublicKeyInfo)."""
    lines = [line.strip() for line in pem.replace(b"\r", b"").split(b"\n")]
    if b"-----BEGIN PUBLIC KEY-----" not in lines or b"-----END PUBLIC KEY-----" not in lines:
        raise NotTheImage("the release key is not a PEM public key")
    body = lines[lines.index(b"-----BEGIN PUBLIC KEY-----") + 1:lines.index(b"-----END PUBLIC KEY-----")]
    return hashlib.sha256(base64.b64decode(b"".join(body), validate=True)).hexdigest()


def description(image: bytes) -> dict:
    """What the image says of itself (main/image_desc.h)."""
    if len(image) < DESC_AT + 16 or image[0] != 0xE9 or image[DESC_AT:DESC_AT + 4] != b"EDBD":
        raise NotTheImage("not an image of ours")
    build, variant, board, low, high = struct.unpack_from("<IBBBB", image, DESC_AT + 4)
    return {"build_number": build, "variant": variant, "board": board, "proto_min": low, "proto_max": high}


def verify_signed_image(data: bytes, manifest: dict, release_pub_pem: bytes, protocol=None) -> dict:
    """The image's own description when ``data`` is the pilot firmware ``manifest`` names, signed by the release key;
    ``NotTheImage`` with the reason otherwise. ``protocol``: the caller's own, which the firmware must speak (None: any)."""
    def need(holds, why):
        if not holds:
            raise NotTheImage(why)

    need(isinstance(manifest, dict) and set(manifest) == KEYS, f"the manifest's keys are not exactly {sorted(KEYS)}")
    build = manifest["build_number"]
    need(type(build) is int and build > 0, f"build_number {build!r}")
    for key, want in (("schema", SCHEMA), ("board", "hat_a"), ("variant", "prod"), ("channel", "pilot"),
                      ("signature_scheme", SCHEME), ("release_tag", release_tag(build)), ("asset_name", asset_name(build))):
        need(manifest[key] == want, f"{key} is {manifest[key]!r}, not {want!r}")
    need(manifest["key_sha256"] == key_sha256(release_pub_pem), "the manifest names another key than the release key")
    need(len(data) == manifest["signed_size"], f"{len(data)} bytes, not {manifest['signed_size']}")
    need(hashlib.sha256(data).hexdigest() == manifest["signed_sha256"], "signed_sha256 differs")
    image, block = data[:-BLOCK], data[-BLOCK:]
    need(hashlib.sha256(image).hexdigest() == manifest["unsigned_sha256"], "unsigned_sha256 differs")
    need(block[:4] == bytes(4), "the signature block's version is not 0")
    _verify(image, block[4:], release_pub_pem)
    own = description(image)
    need((own["build_number"], own["variant"], own["board"]) == (build, VARIANT_PROD, BOARD_HAT_A),
         f"the image says of itself {own}")
    need(type(manifest["protocol"]) is int and manifest["protocol"] == own["proto_max"],
         f"the image speaks protocol {own['proto_max']}, the manifest says {manifest['protocol']!r}")
    need(protocol is None or manifest["protocol"] == protocol, f"the firmware speaks protocol {manifest['protocol']}, not {protocol}")
    return own


def _verify(image, signature, pem):
    from cryptography.exceptions import InvalidSignature  # noqa: PLC0415 - only who checks a signature needs it
    from cryptography.hazmat.primitives import hashes, serialization  # noqa: PLC0415
    from cryptography.hazmat.primitives.asymmetric import ec, utils  # noqa: PLC0415

    key = serialization.load_pem_public_key(pem)
    if not isinstance(key, ec.EllipticCurvePublicKey) or key.curve.name != "secp256r1":
        raise NotTheImage("the release key is not a P-256 key")
    der = utils.encode_dss_signature(int.from_bytes(signature[:32], "big"), int.from_bytes(signature[32:], "big"))
    try:
        key.verify(der, image, ec.ECDSA(hashes.SHA256()))
    except InvalidSignature:
        raise NotTheImage("the signature is not the release key's") from None


def main(argv):
    if len(argv) != 3:
        print(__doc__, file=sys.stderr)
        return 64
    data, manifest, pem = (open(path, "rb").read() for path in argv)  # noqa: SIM115
    try:
        own = verify_signed_image(data, json.loads(manifest), pem)
    except (ValueError, KeyError, TypeError) as exc:
        print(f"fwcheck: {exc}", file=sys.stderr)
        return 1
    print(f"fwcheck: build {own['build_number']}, signed by the release key")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
