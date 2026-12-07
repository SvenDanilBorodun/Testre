# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""No private key anywhere near the native firmware (spec B, B03 acceptance 8; owner Q-B3, D-B19).

The owner holds the firmware release key and the provisioning-authority key offline; only their
public halves are committed, under ``native/firmware/keys/``. No CI run ever signs or provisions.
The needle for a PEM private-key header is assembled at run time, so this file never matches
itself. ``robotis_ai_setup/tests`` as a whole is NOT scanned (``test_phone_camera.py`` carries a
dummy RSA PEM marked for the secret scanner); B's own test files are. B10 extends this file.
"""

from __future__ import annotations

import base64
import glob
import os
import re
import unittest

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_KEYS = os.path.join(_REPO, "native", "firmware", "keys")
ALLOWED_KEY_FILES = {"release_pub.pem", "provision_authority_pub.pem"}
SKIP_DIRS = {".git", "node_modules", "__pycache__"}
# The DER SubjectPublicKeyInfo of an uncompressed P-256 key: ecPublicKey, prime256v1, 65-byte point.
P256_SPKI_PREFIX = bytes.fromhex("3059301306072a8648ce3d020106082a8648ce3d030107034200") + b"\x04"


def _private_key_header():
    # BEGIN PRIVATE KEY, BEGIN EC PRIVATE KEY, BEGIN ENCRYPTED PRIVATE KEY, BEGIN OPENSSH PRIVATE KEY, …
    return re.compile(b"-----BEGIN " + b"[A-Z0-9 ]*" + b"PRIV" + b"ATE KEY-----")


def _files_under(root):
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for name in filenames:
            path = os.path.join(dirpath, name)
            if os.path.isfile(path):
                yield path


def _scanned():
    yield from _files_under(os.path.join(_REPO, "native"))
    yield from _files_under(os.path.join(_REPO, "tools"))
    yield from glob.glob(os.path.join(_REPO, "robotis_ai_setup", "tests", "test_native_*.py"))


def _pem_der(text: str) -> bytes:
    lines = [ln.strip() for ln in text.strip().splitlines()]
    if len(lines) < 3 or lines[0] != "-----BEGIN PUBLIC KEY-----" or lines[-1] != "-----END PUBLIC KEY-----":
        raise ValueError("not a single PUBLIC KEY PEM")
    return base64.b64decode("".join(lines[1:-1]), validate=True)


class NoPrivateKeys(unittest.TestCase):
    def test_no_private_key_header_in_native_tools_or_the_native_tests(self):
        needle = _private_key_header()
        scanned = 0
        offenders = []
        for path in _scanned():
            scanned += 1
            with open(path, "rb") as fh:
                if needle.search(fh.read()):
                    offenders.append(os.path.relpath(path, _REPO))
        self.assertGreater(scanned, 20)
        self.assertEqual(offenders, [])

    def test_the_keys_folder_holds_only_the_two_public_p256_keys(self):
        if not os.path.isdir(_KEYS):
            return  # nothing committed yet: the owner hands the public halves over at B10 (OWNER-KEYS)
        names = set(os.listdir(_KEYS))
        self.assertLessEqual(names, ALLOWED_KEY_FILES, names - ALLOWED_KEY_FILES)
        for name in names:
            with self.subTest(file=name):
                with open(os.path.join(_KEYS, name), encoding="ascii") as fh:
                    der = _pem_der(fh.read())
                self.assertEqual(len(der), len(P256_SPKI_PREFIX) + 64)
                self.assertTrue(der.startswith(P256_SPKI_PREFIX), "not an uncompressed P-256 public key")

    def test_no_workflow_signs_or_provisions(self):
        offenders = []
        for path in _files_under(os.path.join(_REPO, ".github")):
            with open(path, "rb") as fh:
                data = fh.read()
            if b"sign_release.sh" in data or b"--authority-key" in data:
                offenders.append(os.path.relpath(path, _REPO))
        self.assertEqual(offenders, [])


if __name__ == "__main__":
    unittest.main()
