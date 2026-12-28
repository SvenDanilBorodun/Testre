# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""DER ECDSA-P256 signature → the 64-byte big-endian r‖s espsecure takes (spec B, D-B19). Stdlib only.

``openssl dgst -sha256 -sign`` writes ``SEQUENCE { INTEGER r, INTEGER s }`` in DER; espsecure's
pre-calculated-signature path (``sign-data --pub-key … --signature …``) wants r and s as two
32-byte big-endian numbers. The parser is strict DER: short-form lengths, minimal positive
INTEGERs, nothing after the SEQUENCE, 0 < r, s < n. Anything else is refused.
``signed_by_openssl`` is that command, for the bench's programs and the servo tool.

    python3 sig_der_to_raw.py <sig.der> <sig.raw>
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile

# The order of the P-256 group.
N_P256 = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551


class NotSigned(Exception):
    """openssl did not sign."""


class NoOpenssl(NotSigned):
    """There is none on this computer."""


def signed_by_openssl(key: str, data: bytes) -> bytes:
    """The DER signature over ``data`` by the host's openssl. It alone gets the key's path; it asks for the passphrase on the
    terminal itself, and what it writes to stderr names the path, so nobody is shown that."""
    with tempfile.TemporaryDirectory() as folder:
        name = os.path.join(folder, "data")
        with open(name, "wb") as fh:
            fh.write(data)
        try:
            done = subprocess.run(["openssl", "dgst", "-sha256", "-sign", key, name], capture_output=True)  # noqa: S603, S607
        except OSError:
            raise NoOpenssl("openssl was not found: it must be on this window's PATH") from None
    if done.returncode:
        raise NotSigned("openssl did not sign: is the key's medium mounted, the passphrase right?")
    return done.stdout


def _integer(der: bytes, i: int) -> tuple[int, int]:
    if i + 2 > len(der) or der[i] != 0x02:
        raise ValueError("expected an INTEGER")
    n = der[i + 1]
    # A long-form length byte (0x80 and up) is longer than any P-256 signature: refused here too.
    if n == 0 or i + 2 + n > len(der):
        raise ValueError("INTEGER length out of range")
    body = der[i + 2:i + 2 + n]
    if body[0] & 0x80:
        raise ValueError("negative INTEGER")
    if n > 1 and body[0] == 0 and not body[1] & 0x80:
        raise ValueError("INTEGER with a redundant leading zero")
    return int.from_bytes(body, "big"), i + 2 + n


def der_to_raw(der: bytes) -> bytes:
    """r‖s (64 bytes) of a strict-DER ECDSA-P256 signature; ValueError for anything else."""
    der = bytes(der)
    if len(der) < 2 or der[0] != 0x30:
        raise ValueError("expected a SEQUENCE")
    # Short form only: a long-form length byte (0x80 and up) never equals the rest of a signature.
    if der[1] != len(der) - 2:
        raise ValueError("SEQUENCE length disagrees with the data")
    r, i = _integer(der, 2)
    s, i = _integer(der, i)
    if i != len(der):
        raise ValueError("bytes after the second INTEGER")
    for value in (r, s):
        if not 0 < value < N_P256:
            raise ValueError("r or s outside 1 .. n-1")
    return r.to_bytes(32, "big") + s.to_bytes(32, "big")


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("usage: sig_der_to_raw.py <sig.der> <sig.raw>", file=sys.stderr)
        return 2
    with open(argv[1], "rb") as fh:
        der = fh.read()
    try:
        raw = der_to_raw(der)
    except ValueError as exc:
        print(f"sig_der_to_raw.py: refused: {exc}", file=sys.stderr)
        return 1
    with open(argv[2], "wb") as fh:
        fh.write(raw)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
