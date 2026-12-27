# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The built image under another number and other keys, whole again (spec B, B10): what an update test needs two of.

The image under test can take no update of its own: the private half of its scratch key was never written. So the two
public keys in it, 64 bytes each, are exchanged for throwaway ones made in this process, and the build number in
``bp_image_desc_t`` for another; the ESP image's checksum and its SHA-256 are made right again. Every instruction stays the
one that was built.
"""

from __future__ import annotations

import hashlib
import struct

HEADER = 24                 # esp_image_header_t; byte 1: segments, byte 23: a SHA-256 follows the checksum
DESC_AT = 288               # bp_image_desc_t
CHECKSUM_SEED = 0xEF


def new_key():
    from cryptography.hazmat.primitives.asymmetric import ec  # noqa: PLC0415 - in the container, never at import

    return ec.generate_private_key(ec.SECP256R1())


def raw_public(key) -> bytes:
    numbers = key.public_key().public_numbers()
    return numbers.x.to_bytes(32, "big") + numbers.y.to_bytes(32, "big")


def sign_raw(key, message: bytes) -> bytes:
    from cryptography.hazmat.primitives import hashes  # noqa: PLC0415
    from cryptography.hazmat.primitives.asymmetric import ec, utils  # noqa: PLC0415

    r, s = utils.decode_dss_signature(key.sign(message, ec.ECDSA(hashes.SHA256())))
    return r.to_bytes(32, "big") + s.to_bytes(32, "big")


def signed(image: bytes, key) -> bytes:
    """With espsecure's version-1 block: u32 0 and r‖s."""
    return image + bytes(4) + sign_raw(key, image)


def segments(image: bytes):
    """[(offset, size)] of the segments' data, and where the checksum lies."""
    if image[0] != 0xE9:
        raise ValueError("not an ESP image")
    at, out = HEADER, []
    for _ in range(image[1]):
        size = struct.unpack_from("<I", image, at + 4)[0]
        out.append((at + 8, size))
        at += 8 + size
    return out, at | 15


def whole(image: bytes) -> int:
    """The length of the whole image at the start of ``image`` (a slot's bytes), or 0."""
    try:
        parts, at = segments(image)
        check = CHECKSUM_SEED
        for start, size in parts:
            check ^= _xor(image[start:start + size])
        end = at + 1
        if image[at] != check or not image[23]:
            return 0
        return end + 32 if hashlib.sha256(image[:end]).digest() == image[end:end + 32] else 0
    except (IndexError, struct.error, ValueError):
        return 0


def _xor(data: bytes) -> int:
    value = 0
    words = len(data) // 8 * 8
    for (word,) in struct.iter_unpack("<Q", data[:words]):
        value ^= word
    out = 0
    for byte in value.to_bytes(8, "little") + data[words:]:
        out ^= byte
    return out


def changed(image: bytes, *, build=None, variant=None, board=None, replace=()) -> bytes:
    """``image`` with another description, and each (old, new) of ``replace`` exchanged where it stands, once; whole."""
    out = bytearray(image)
    if out[DESC_AT:DESC_AT + 4] != b"EDBD":
        raise ValueError("no bp_image_desc_t")
    if build is not None:
        struct.pack_into("<I", out, DESC_AT + 4, build)
    for at, value in ((8, variant), (9, board)):
        if value is not None:
            out[DESC_AT + at] = value
    for old, new in replace:
        if len(old) != len(new) or out.count(old) != 1:
            raise ValueError(f"{out.count(old)} places hold the {len(old)} bytes to exchange")
        at = out.index(old)
        out[at:at + len(old)] = new
    parts, at = segments(out)
    out[at] = CHECKSUM_SEED
    for start, size in parts:
        out[at] ^= _xor(out[start:start + size])
    out[at + 1:at + 33] = hashlib.sha256(out[:at + 1]).digest()
    if whole(out) != len(image):
        raise ValueError("the image is not whole after the change")
    return bytes(out)
