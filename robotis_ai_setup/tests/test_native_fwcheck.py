# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The one check of a signed firmware (spec B §8.11, B10 acceptance 4; ``edubotics_boardproto/fwcheck.py``): it accepts what
the release key signed and refuses each single deviation. The keys live in this process only.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(_REPO, "native", "protocol"))

from edubotics_boardproto import fwcheck  # noqa: E402

try:
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec, utils
except ImportError:  # pragma: no cover - depends on the environment
    ec = None


def pem_of(key):
    return key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)


def image_of(build=7, variant=1, board=1, low=1, high=1):
    return b"\xe9" + bytes(287) + b"EDBD" + build.to_bytes(4, "little") + bytes([variant, board, low, high]) + bytes(4) + b"code" * 200


def block_of(key, image, version=bytes(4)):
    r, s = utils.decode_dss_signature(key.sign(image, ec.ECDSA(hashes.SHA256())))
    return version + r.to_bytes(32, "big") + s.to_bytes(32, "big")


def manifest_of(data, pem, build=7, **changed):
    return {"schema": "edubotics-firmware-manifest/1", "board": "hat_a", "variant": "prod", "channel": "pilot",
            "build_number": build, "protocol": 1, "fw_version": f"b{build}-prod", "commit": "0" * 40,
            "unsigned_sha256": hashlib.sha256(data[:-68]).hexdigest(), "signed_sha256": hashlib.sha256(data).hexdigest(),
            "signed_size": len(data), "signature_scheme": "esp-ecdsa-p256-v1", "key_sha256": fwcheck.key_sha256(pem),
            "release_tag": f"hat-a-fw-b{build}", "asset_name": f"edubotics-hat_a-prod-b{build}.bin", **changed}


class Verify(unittest.TestCase):
    def setUp(self):
        if ec is None:
            if os.environ.get("GITHUB_ACTIONS"):
                self.fail("cryptography is not installed")
            self.skipTest("cryptography is not installed")
        self.key, self.stranger = (ec.generate_private_key(ec.SECP256R1()) for _ in range(2))
        self.pem = pem_of(self.key)
        self.image = image_of()
        self.data = self.image + block_of(self.key, self.image)

    def refused(self, data, manifest, why, pem=None, protocol=1):
        with self.assertRaises(fwcheck.NotTheImage) as caught:
            fwcheck.verify_signed_image(data, manifest, pem or self.pem, protocol)
        self.assertIn(why, str(caught.exception))

    def test_the_release_keys_image_is_accepted(self):
        own = fwcheck.verify_signed_image(self.data, manifest_of(self.data, self.pem), self.pem, 1)
        self.assertEqual(own, {"build_number": 7, "variant": 1, "board": 1, "proto_min": 1, "proto_max": 1})

    def test_each_field_of_the_manifest(self):
        good = manifest_of(self.data, self.pem)
        for key, value in (("schema", "edubotics-firmware-manifest/2"), ("board", "hat_b"), ("variant", "bench"),
                           ("channel", "bench"), ("build_number", 8), ("build_number", 0), ("build_number", "7"),
                           ("build_number", True), ("protocol", 2), ("protocol", True), ("unsigned_sha256", "0" * 64),
                           ("signed_sha256", "0" * 64), ("signed_size", len(self.data) + 1), ("signature_scheme", "rsa"),
                           ("key_sha256", "0" * 64), ("release_tag", "hat-a-fw-b8"), ("asset_name", "x.bin")):
            with self.subTest(key=key, value=value):
                self.refused(self.data, dict(good, **{key: value}), "")
        self.refused(self.data, {k: v for k, v in good.items() if k != "commit"}, "keys")
        self.refused(self.data, dict(good, more=1), "keys")

    def test_a_file_that_is_not_the_signed_one_under_a_manifest_that_fits_it(self):
        """The hashes agree in every case: only the signature is left to say no."""
        def flipped(at):
            return self.data[:at] + bytes([self.data[at] ^ 1]) + self.data[at + 1:]
        size = len(self.image)
        for name, data, why in (("one byte of the image", flipped(600), "signature"), ("one byte of the signature", flipped(size + 20), "signature"),
                                ("the block's version", flipped(size), "version"),
                                ("a stranger's signature", self.image + block_of(self.stranger, self.image), "signature"),
                                ("no signature", self.image + bytes(68), "signature"),
                                ("another image's signature", self.image + block_of(self.key, image_of(8)), "signature")):
            with self.subTest(data=name):
                self.refused(data, manifest_of(data, self.pem), why)

    def test_a_signed_image_that_says_something_else_of_itself(self):
        for name, image in (("another build", image_of(8)), ("a bench image", image_of(variant=2)), ("another board", image_of(board=2)),
                            ("another protocol", image_of(high=2)), ("no description", self.image[:288] + b"XXXX" + self.image[292:])):
            with self.subTest(image=name):
                data = image + block_of(self.key, image)
                self.refused(data, manifest_of(data, self.pem), "image")

    def test_the_callers_own_key_and_protocol(self):
        self.refused(self.data, manifest_of(self.data, self.pem), "another key", pem=pem_of(self.stranger))
        self.refused(self.data, manifest_of(self.data, self.pem), "protocol", protocol=2)
        wide = image_of(high=2)
        data = wide + block_of(self.key, wide)
        fwcheck.verify_signed_image(data, manifest_of(data, self.pem, protocol=2), self.pem, 2)

    def test_too_short_for_anything(self):
        for data in (b"", bytes(68), self.data[:200]):
            with self.subTest(size=len(data)):
                self.refused(data, manifest_of(data, self.pem), "")

    def test_as_a_single_file(self):
        """sign_release.sh mounts it alone into the toolchain's container."""
        with tempfile.TemporaryDirectory() as folder:
            paths = {}
            for name, data in (("signed.bin", self.data), ("bad.bin", self.data[:-1] + b"\0"), ("pub.pem", self.pem),
                               ("manifest.json", json.dumps(manifest_of(self.data, self.pem)).encode())):
                paths[name] = os.path.join(folder, name)
                with open(paths[name], "wb") as fh:
                    fh.write(data)
            for name, code in (("signed.bin", 0), ("bad.bin", 1)):
                done = subprocess.run([sys.executable, "-I", fwcheck.__file__, paths[name], paths["manifest.json"], paths["pub.pem"]],
                                      capture_output=True, text=True, timeout=60)
                self.assertEqual(done.returncode, code, done.stderr)


if __name__ == "__main__":
    unittest.main()
