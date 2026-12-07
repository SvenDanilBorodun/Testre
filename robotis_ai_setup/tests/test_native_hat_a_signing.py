# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Key custody of ``sign_release.sh`` and the DER → r‖s converter (spec B, B03 acceptance 6 and 7; D-B19).

``Custody`` runs the script under ``bash`` on a temporary copy of the tree (its own git work
tree), with a stub ``openssl``, ``docker``, ``cp``, ``mv`` and ``cat`` first on ``PATH`` that
record their argv and never touch a key. Nothing here signs anything for real; the real path
(host openssl → sig_der_to_raw.py → espsecure assemble and verify) is ``sign_release.sh
--self-test``, a local Docker run.

``DerToRaw`` signs with ``cryptography`` in memory (no key is ever written). Under GitHub Actions
a missing ``cryptography`` fails the test (CI's python-tests installs it for the cloud API).
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import random
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_HAT = os.path.join(_REPO, "native", "firmware", "hat_a")
if _HAT not in sys.path:
    sys.path.insert(0, _HAT)

try:  # the test signs in memory; the converter itself is stdlib only
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature, encode_dss_signature
    from cryptography.exceptions import InvalidSignature
except ImportError:  # pragma: no cover - depends on the environment
    ec = None

# A fixed, valid DER ECDSA signature (r, s < n) the stub openssl writes; its value is irrelevant.
_STUB_DER_HEX = (
    "3044022011223344556677889900aabbccddeeff11223344556677889900aabbccddeeff"
    "02200102030405060708090a0b0c0d0e0f101112131415161718191a1b1c1d1e1f20"
)

_STUB = r'''#!/usr/bin/env python3
"""Test stub: records its argv (one JSON line per call) and fakes just enough output."""
import json, os, sys
name = os.path.basename(sys.argv[0])
args = sys.argv[1:]
with open(os.environ["STUB_LOG"], "a", encoding="utf-8") as fh:
    fh.write(json.dumps([name] + args) + "\n")
if name == "docker":
    # What the container sees, recorded at call time (the script deletes its temporary files).
    seen = {}
    for i, a in enumerate(args):
        if a == "-v":
            hostpath, cpath = args[i + 1].split(":")[:2]
            if os.path.isfile(hostpath):
                with open(hostpath, "rb") as fh:
                    seen[cpath] = fh.read().hex()
            else:
                seen[cpath] = sorted(os.listdir(hostpath)) if os.path.isdir(hostpath) else None
    with open(os.environ["STUB_LOG"] + ".mounts", "a", encoding="utf-8") as fh:
        fh.write(json.dumps(seen) + "\n")
if name == "openssl":
    if "-out" in args:
        with open(args[args.index("-out") + 1], "wb") as fh:
            fh.write(bytes.fromhex(os.environ["STUB_DER_HEX"]))
    sys.exit(0)
if name == "docker":
    mounts = {}
    for i, a in enumerate(args):
        if a == "-v":
            spec = args[i + 1].split(":")
            mounts[spec[1]] = spec[0]
    def host(path):
        for cpath, hpath in mounts.items():
            if path == cpath:
                return hpath
            if path.startswith(cpath + "/"):
                return os.path.join(hpath, path[len(cpath) + 1:])
        raise SystemExit("stub docker: unmapped path " + path)
    if "sign-data" in args or "sign_data" in args:
        out = host(args[args.index("--output") + 1])
        image = host(args[-1])
        sig = host(args[args.index("--signature") + 1])
        with open(image, "rb") as fh:
            data = fh.read()
        with open(sig, "rb") as fh:
            raw = fh.read()
        with open(out, "wb") as fh:
            fh.write(data + b"\x00\x00\x00\x00" + raw)
        print("Pre-calculated signatures found")
        sys.exit(0)
    if "verify-signature" in args or "verify_signature" in args:
        print("Signature is valid.")
        sys.exit(0)
    sys.exit(0)
# cp, mv and cat: recorded only; the script must not need them
sys.exit(97)
'''


def _need_crypto(test):
    if ec is not None:
        return
    reason = "cryptography is not installed: the DER conversion is not checked against real signatures"
    if os.environ.get("GITHUB_ACTIONS"):
        test.fail(reason)
    test.skipTest(reason)


def _pem_public(key):
    return key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)


def _der(pem: bytes) -> bytes:
    return base64.b64decode(b"".join(line for line in pem.splitlines() if line and not line.startswith(b"-----")))


def _fingerprint(pem: bytes) -> str:
    return hashlib.sha256(_der(pem)).hexdigest()


class _Tree:
    """A temporary copy of the tree holding the script (its own git work tree), stubs and a build."""

    def __init__(self, test, *, pem: bytes, variant="bench", key_kind="bench", release_pem: bytes | None = None):
        self.root = tempfile.mkdtemp(prefix="signtree_")
        test.addCleanup(shutil.rmtree, self.root, True)
        self.repo = os.path.join(self.root, "repo")
        hat = os.path.join(self.repo, "native", "firmware", "hat_a")
        os.makedirs(os.path.join(hat, "tools"))
        for name in ("sign_release.sh", "keypath.sh", "sig_der_to_raw.py", "tools/fwsign.py", "tools/fwbuild.py"):
            shutil.copy2(os.path.join(_HAT, name), os.path.join(hat, name))
        if release_pem is not None:
            keys = os.path.join(self.repo, "native", "firmware", "keys")
            os.makedirs(keys)
            with open(os.path.join(keys, "release_pub.pem"), "wb") as fh:
                fh.write(release_pem)
        subprocess.run(["git", "init", "-q", self.repo], check=True)
        self.script = os.path.join(hat, "sign_release.sh")
        build = os.path.join(hat, "build", variant)
        os.makedirs(build)
        self.image = os.path.join(build, "edubotics_hat_a.bin")
        # The image carries the compiled key as ESP-IDF's verifier reads it: the raw 64-byte X‖Y.
        image = b"\xe9" + bytes(287) + b"EDBD" + bytes(200) + _der(pem)[-64:] + bytes(300)
        with open(self.image, "wb") as fh:
            fh.write(image)
        with open(os.path.join(build, "verification_pub.pem"), "wb") as fh:
            fh.write(pem)
        manifest = {
            "variant": variant,
            "app_sha256": hashlib.sha256(image).hexdigest(),
            "build_number": 7,
            "commit": "0" * 40,
            "fw_version": f"b7-{variant}",
            "key": _fingerprint(pem),
            "key_kind": key_kind,
        }
        self.manifest_path = os.path.join(build, "BUILD-MANIFEST.json")
        self.write_manifest(manifest)
        self.stubs = os.path.join(self.root, "stubs")
        os.makedirs(self.stubs)
        for name in ("openssl", "docker", "cp", "mv", "cat"):
            path = os.path.join(self.stubs, name)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(_STUB)
            os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        self.log = os.path.join(self.root, "stub_calls.jsonl")
        self.outside = os.path.join(self.root, "medium")
        os.makedirs(self.outside)
        self.key = os.path.join(self.outside, "bench_key.pem")
        with open(self.key, "w", encoding="utf-8") as fh:
            fh.write("not a key: the stub openssl never reads it\n")

    def write_manifest(self, manifest):
        with open(self.manifest_path, "w", encoding="utf-8") as fh:
            json.dump(manifest, fh)

    def manifest(self):
        with open(self.manifest_path, encoding="utf-8") as fh:
            return json.load(fh)

    def run(self, *args, env_extra=None):
        env = {k: v for k, v in os.environ.items() if k not in ("CI", "GITHUB_ACTIONS")}
        env["PATH"] = self.stubs + os.pathsep + env.get("PATH", "")
        env["STUB_LOG"] = self.log
        env["STUB_DER_HEX"] = _STUB_DER_HEX
        env.update(env_extra or {})
        return subprocess.run(["bash", self.script, *args], capture_output=True, text=True, env=env, timeout=120)

    def calls(self):
        if not os.path.exists(self.log):
            return []
        with open(self.log, encoding="utf-8") as fh:
            return [json.loads(line) for line in fh if line.strip()]


_FALLBACK_KEYS = iter(range(1, 1 << 16))


def _a_public_pem():
    """A fresh P-256 public key (without cryptography: a well-formed P-256 SubjectPublicKeyInfo,
    different on every call; nothing verifies with it)."""
    if ec is not None:
        return _pem_public(ec.generate_private_key(ec.SECP256R1()))
    der = bytes.fromhex("3059301306072a8648ce3d020106082a8648ce3d03010703420004") + bytes(62) + \
        next(_FALLBACK_KEYS).to_bytes(2, "big")
    body = base64.b64encode(der).decode()
    lines = "\n".join(body[i:i + 64] for i in range(0, len(body), 64))
    return f"-----BEGIN PUBLIC KEY-----\n{lines}\n-----END PUBLIC KEY-----\n".encode()


class Custody(unittest.TestCase):
    def test_refuses_under_ci_before_touching_anything(self):
        tree = _Tree(self, pem=_a_public_pem())
        for var in ("CI", "GITHUB_ACTIONS"):
            with self.subTest(var=var):
                result = tree.run("--channel", "bench", "--image", tree.image, "--key", tree.key,
                                  env_extra={var: "true"})
                self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
                self.assertEqual(tree.calls(), [])
                self.assertNotIn(tree.key, result.stdout + result.stderr)
        result = tree.run("--self-test", env_extra={"CI": "true"})
        self.assertEqual(result.returncode, 2)
        self.assertEqual(tree.calls(), [])

    def test_refuses_a_key_inside_the_work_tree_also_through_a_symlink(self):
        tree = _Tree(self, pem=_a_public_pem())
        inside = os.path.join(tree.repo, "secret.pem")
        with open(inside, "w", encoding="utf-8") as fh:
            fh.write("x\n")
        link = os.path.join(tree.outside, "link.pem")
        os.symlink(inside, link)
        dirlink = os.path.join(tree.root, "dirlink")
        os.symlink(tree.repo, dirlink)
        for key in (inside, link, os.path.join(dirlink, "secret.pem")):
            with self.subTest(key=key):
                result = tree.run("--channel", "bench", "--image", tree.image, "--key", key)
                self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
                self.assertEqual(tree.calls(), [])
                self.assertNotIn(key, result.stdout + result.stderr)
                self.assertNotIn(inside, result.stdout + result.stderr)

    def test_refuses_a_missing_key(self):
        tree = _Tree(self, pem=_a_public_pem())
        missing = os.path.join(tree.outside, "nope.pem")
        result = tree.run("--channel", "bench", "--image", tree.image, "--key", missing)
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertEqual(tree.calls(), [])
        self.assertNotIn(missing, result.stdout + result.stderr)
        result = tree.run("--channel", "bench", "--image", tree.image)
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertEqual(tree.calls(), [])

    def test_the_key_path_reaches_only_the_host_openssl_sign(self):
        pem = _a_public_pem()
        tree = _Tree(self, pem=pem)
        result = tree.run("--channel", "bench", "--image", tree.image, "--key", tree.key)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        output = result.stdout + result.stderr
        self.assertNotIn(tree.key, output)
        self.assertIn("key: (outside the repository)", output)
        calls = tree.calls()
        with_key = [c for c in calls if any(tree.key in a for a in c)]
        self.assertEqual(len(with_key), 1, calls)
        sign = with_key[0]
        self.assertEqual(sign[:3], ["openssl", "dgst", "-sha256"])
        self.assertEqual(sign[sign.index("-sign") + 1], tree.key)
        self.assertFalse([c for c in calls if c[0] in ("cp", "mv", "cat")], calls)
        dockers = [c for c in calls if c[0] == "docker"]
        self.assertEqual(len(dockers), 2, calls)
        with open(tree.log + ".mounts", encoding="utf-8") as fh:
            seen = [json.loads(line) for line in fh]
        for call, contents in zip(dockers, seen):
            self.assertNotIn("-e", call)
            self.assertNotIn("--env", call)
            self.assertFalse([a for a in call if a.startswith("--mount") or a.startswith("--volume")])
            mounts = [call[i + 1] for i, a in enumerate(call) if a == "-v"]
            for spec in mounts:
                hostpath, cpath = spec.split(":")[:2]
                content = contents[cpath]
                if cpath == "/out":
                    self.assertIsInstance(content, list)  # the output folder: nothing in it but our own output
                    self.assertLessEqual(set(content), {"edubotics_hat_a.bin"})
                    continue
                self.assertTrue(cpath in ("/in/pub.pem", "/in/image.bin", "/in/sig.raw"), spec)
                data = bytes.fromhex(content)
                if cpath == "/in/image.bin":
                    self.assertEqual(os.path.realpath(hostpath), os.path.realpath(tree.image))
                elif cpath == "/in/pub.pem":
                    self.assertEqual(_fingerprint(data), _fingerprint(pem))
                    self.assertNotIn(b"PRIVATE", data)
                else:
                    self.assertEqual(len(data), 64)
                    self.assertFalse(os.path.exists(hostpath), "the temporary signature outlived the run")
        signed_dir = os.path.join(os.path.dirname(tree.image), "signed-bench")
        manifest_path = os.path.join(signed_dir, "SIGNED-MANIFEST.json")
        with open(manifest_path, encoding="utf-8") as fh:
            signed = json.load(fh)
        with open(tree.image, "rb") as fh:
            unsigned = fh.read()
        self.assertEqual(signed["unsigned_sha256"], hashlib.sha256(unsigned).hexdigest())
        self.assertEqual(signed["signed_size"], len(unsigned) + 68)
        self.assertEqual(signed["channel"], "bench")
        self.assertEqual(signed["variant"], "bench")
        self.assertEqual(signed["key_sha256"], _fingerprint(pem))
        # The temporary files are gone, and none was written inside the repository but the output.
        leftovers = [p for p in os.listdir(signed_dir) if p not in ("SIGNED-MANIFEST.json", "edubotics_hat_a.bin")]
        self.assertEqual(leftovers, [])

    def test_a_scratch_key_manifest_is_refused(self):
        tree = _Tree(self, pem=_a_public_pem(), key_kind="scratch")
        result = tree.run("--channel", "bench", "--image", tree.image, "--key", tree.key)
        self.assertEqual(result.returncode, 3, result.stdout + result.stderr)
        self.assertIn("scratch-key build", result.stderr)  # refused as scratch, whatever the channel wants
        self.assertEqual(tree.calls(), [])

    def test_bench_channel_refuses_a_prod_image_and_the_release_key(self):
        pem = _a_public_pem()
        tree = _Tree(self, pem=pem, variant="prod", key_kind="release")
        result = tree.run("--channel", "bench", "--image", tree.image, "--key", tree.key)
        self.assertEqual(result.returncode, 3, result.stdout + result.stderr)
        self.assertEqual(tree.calls(), [])
        # A bench image built with the release key's public half: refused, the release key signs only pilots.
        tree = _Tree(self, pem=pem, variant="bench", key_kind="bench", release_pem=pem)
        result = tree.run("--channel", "bench", "--image", tree.image, "--key", tree.key)
        self.assertEqual(result.returncode, 3, result.stdout + result.stderr)
        self.assertIn("release key", result.stdout + result.stderr)
        self.assertEqual(tree.calls(), [])

    def test_an_image_that_differs_from_its_manifest_is_refused(self):
        tree = _Tree(self, pem=_a_public_pem())
        manifest = tree.manifest()
        manifest["app_sha256"] = "0" * 64
        tree.write_manifest(manifest)
        result = tree.run("--channel", "bench", "--image", tree.image, "--key", tree.key)
        self.assertEqual(result.returncode, 3, result.stdout + result.stderr)
        self.assertEqual(tree.calls(), [])
        # The manifest names another compiled key than the one beside and inside the image.
        tree = _Tree(self, pem=_a_public_pem())
        manifest = tree.manifest()
        manifest["key"] = "f" * 64
        tree.write_manifest(manifest)
        result = tree.run("--channel", "bench", "--image", tree.image, "--key", tree.key)
        self.assertEqual(result.returncode, 3, result.stdout + result.stderr)
        self.assertEqual(tree.calls(), [])
        # The key beside the image is not inside it.
        tree = _Tree(self, pem=_a_public_pem())
        other = _a_public_pem()
        with open(os.path.join(os.path.dirname(tree.image), "verification_pub.pem"), "wb") as fh:
            fh.write(other)
        manifest = tree.manifest()
        manifest["key"] = _fingerprint(other)
        tree.write_manifest(manifest)
        result = tree.run("--channel", "bench", "--image", tree.image, "--key", tree.key)
        self.assertEqual(result.returncode, 3, result.stdout + result.stderr)
        self.assertEqual(tree.calls(), [])
        # No public key beside the image at all.
        tree = _Tree(self, pem=_a_public_pem())
        os.remove(os.path.join(os.path.dirname(tree.image), "verification_pub.pem"))
        result = tree.run("--channel", "bench", "--image", tree.image, "--key", tree.key)
        self.assertEqual(result.returncode, 3, result.stdout + result.stderr)
        self.assertEqual(tree.calls(), [])

    def test_the_pilot_channel_is_not_in_this_script_yet(self):
        # B10 adds --channel pilot behind PilotGate; until then no prod image can be signed at all.
        tree = _Tree(self, pem=_a_public_pem(), variant="prod", key_kind="release")
        result = tree.run("--channel", "pilot", "--image", tree.image, "--key", tree.key)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(tree.calls(), [])


class DerToRaw(unittest.TestCase):
    def setUp(self):
        import sig_der_to_raw  # noqa: PLC0415 - the module under test lives in hat_a
        self.mod = sig_der_to_raw

    def test_round_trip_of_1000_signatures(self):
        _need_crypto(self)
        key = ec.generate_private_key(ec.SECP256R1())
        public = key.public_key()
        rng = random.Random(0xB03)
        for i in range(1000):
            data = rng.randbytes(rng.randrange(1, 300))
            der = key.sign(data, ec.ECDSA(hashes.SHA256()))
            raw = self.mod.der_to_raw(der)
            self.assertEqual(len(raw), 64)
            r, s = int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big")
            self.assertEqual((r, s), decode_dss_signature(der))
            public.verify(encode_dss_signature(r, s), data, ec.ECDSA(hashes.SHA256()))
            if i == 0:
                with self.assertRaises(InvalidSignature):
                    public.verify(encode_dss_signature(r, (s + 1) % (2 ** 256)), data, ec.ECDSA(hashes.SHA256()))

    def test_malformed_der_is_refused(self):
        good = bytes.fromhex(_STUB_DER_HEX)
        self.assertEqual(len(self.mod.der_to_raw(good)), 64)
        bad = {
            "empty": b"",
            "truncated": good[:-1],
            "truncated_header": good[:1],
            "over_long": good + b"\x00",
            "outer_length_short": bytes([0x30, good[1] - 1]) + good[2:],
            "not_a_sequence": bytes([0x31]) + good[1:],
            "r_not_integer": good[:2] + bytes([0x04]) + good[3:],
            "s_not_integer": good[:2 + 2 + 32] + bytes([0x04]) + good[2 + 2 + 32 + 1:],
            "long_form_length": bytes([0x30, 0x81, good[1]]) + good[2:],
            "long_form_integer": bytes([0x30, good[1] + 1, 0x02, 0x81, 0x20]) + good[4:],
            "negative_r": bytes.fromhex("30440220") + bytes([0x81]) + good[5:],
            "padded_r": bytes.fromhex("3045022100") + good[4:36] + good[36:],
            "zero_r": bytes.fromhex("3025020100") + good[36:],
            "r_too_big": bytes.fromhex("3045022100") + b"\xff" * 32 + good[36:],
        }
        for name, der in bad.items():
            with self.subTest(case=name):
                with self.assertRaises(ValueError):
                    self.mod.der_to_raw(der)

    def test_the_command_line_writes_64_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, "sig.der")
            dst = os.path.join(tmp, "sig.raw")
            with open(src, "wb") as fh:
                fh.write(bytes.fromhex(_STUB_DER_HEX))
            result = subprocess.run([sys.executable, os.path.join(_HAT, "sig_der_to_raw.py"), src, dst],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            with open(dst, "rb") as fh:
                self.assertEqual(len(fh.read()), 64)
            with open(src, "wb") as fh:
                fh.write(b"\x30\x00")
            result = subprocess.run([sys.executable, os.path.join(_HAT, "sig_der_to_raw.py"), src, dst],
                                    capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)


if __name__ == "__main__":
    unittest.main()
