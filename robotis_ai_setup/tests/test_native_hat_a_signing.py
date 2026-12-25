# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Key custody of ``sign_release.sh``, its pilot gate and the DER → r‖s converter (spec B, B03 acceptance 6 and 7, B10
acceptance 4; D-B18, D-B19).

``Custody`` runs the script under ``bash`` on a temporary copy of the tree (its own git work
tree), with a stub ``openssl``, ``docker``, ``cp``, ``mv`` and ``cat`` first on ``PATH`` that
record their argv and never touch a key. Nothing here signs anything for real; the real path
(host openssl → sig_der_to_raw.py → espsecure assemble and verify) is ``sign_release.sh
--self-test``, a local Docker run.

``DerToRaw`` signs with ``cryptography`` in memory (no key is ever written). Under GitHub Actions
a missing ``cryptography`` fails the test (CI's native-tests job installs it).
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import random
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_HAT = os.path.join(_REPO, "native", "firmware", "hat_a")
for _p in (_HAT, os.path.join(_HAT, "tools"), os.path.join(_REPO, "native", "protocol"), os.path.join(_REPO, "native", "bench")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import update_ground  # noqa: E402
from lib import record as bench_record  # noqa: E402

GROUND_FILES = (*update_ground.UPDATE_FILES, *update_ground.START_FILES, *update_ground.SETTINGS_FILES, update_ground.TOOLCHAIN_FILE)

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

    FILES = ("sign_release.sh", "keypath.sh", "sig_der_to_raw.py", "tools/fwsign.py", "tools/fwbuild.py", "tools/pilot_gate.py", "tools/update_ground.py")

    def __init__(self, test, *, pem: bytes, variant="bench", key_kind="bench", release_pem: bytes | None = None):
        self.root = tempfile.mkdtemp(prefix="signtree_")
        test.addCleanup(shutil.rmtree, self.root, True)
        self.repo = os.path.join(self.root, "repo")
        hat = os.path.join(self.repo, "native", "firmware", "hat_a")
        os.makedirs(os.path.join(hat, "tools"))
        for name in self.FILES:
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
        image = (b"\xe9" + bytes(287) + b"EDBD" + bytes([7, 0, 0, 0, {"prod": 1, "bench": 2}[variant], 1, 1, 1]) + bytes(192) +
                 _der(pem)[-64:] + bytes(300))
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
                    with open(tree.image, "rb") as fh:
                        self.assertEqual(data, fh.read())
                    self.assertFalse(os.path.exists(hostpath), "the script's own copy outlived the run")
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


def accepted_records(gate, **changes):
    return dict({"gate": gate, "record_ids": [f"{gate}-20270105-1"], "decision": "approved", "bars": {}, "owner_text": "yes",
                 "date": "2027-01-05"}, **changes)


OWNER_FW_CI = {"gate": "OWNER-FW-CI", "record_ids": [], "decision": "approved", "bars": {}, "owner_text": "yes", "date": "2026-12-24"}
BENCH = os.path.join("native", "bench")


class _PilotTree(_Tree):
    """A tree in which a pilot may be signed: every key committed, every check passed, nothing unmeasured."""

    def __init__(self, test):
        self.private = ec.generate_private_key(ec.SECP256R1()) if ec is not None else None
        pem = _pem_public(self.private) if self.private else _a_public_pem()
        super().__init__(test, pem=pem, variant="prod", key_kind="release", release_pem=pem)
        self.pem, authority = pem, _a_public_pem()
        self.put("native/firmware/keys/provision_authority_pub.pem", authority)
        for name in ("lib/record.py", "schema/signoff-1.json", "schema/bench-record-1.json", "unmeasured.py"):
            with open(os.path.join(_REPO, BENCH, name), "rb") as fh:
                self.put(f"native/bench/{name}", fh.read())
        self.put("native/bench/unmeasured.json", b"[]")
        self.signoff("OWNER-FW-CI-1", OWNER_FW_CI)
        for name in GROUND_FILES:
            with open(os.path.join(_REPO, "native", "firmware", *name.split("/")), "rb") as fh:
                self.put(f"native/firmware/{name}", fh.read())
        for gate in ("P7", "HIL"):
            self.record(gate)
            self.signoff(f"{gate}-1", accepted_records(gate))
        self.put("native/firmware/core/generated/bp_msgs.h", b"#define BP_PROTOCOL_FROZEN 1\n")
        self.put("native/protocol/FROZEN-DFU.json", {})
        self.put(".gitignore", b"native/**/build/\n__pycache__/\nnative/**/*.pem\n!native/firmware/keys/*_pub.pem\n")
        self.write_manifest(dict(self.manifest(), authority_key=_fingerprint(authority), repro="identical", map_check="pass",
                                 config_check="pass", key_check="pass", qemu_vectors="pass", qemu_board="pass"))

    def put(self, name, data):
        path = os.path.join(self.repo, *name.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as fh:
            fh.write(data if isinstance(data, bytes) else json.dumps(data).encode())
        return path

    def record(self, gate, name=None, **parameters):
        """The bench's record of ``gate``, as its program writes it."""
        root = os.path.join(self.repo, "native", "bench", "records", "phase1")
        shutil.rmtree(os.path.join(root, f"{name or gate}-20270105-1"), True)
        if gate == "P7":
            parameters = {"update_ground": update_ground.fingerprint(os.path.join(self.repo, "native", "firmware")), **parameters}
        rig = bench_record.rig(argparse.Namespace(arm_serial="V1-TEST", supply="t", pc_model="t", os_build="t", cpu="t", ram_gb=8, power="mains"))
        return bench_record.write_record(name or gate, os.path.join(_REPO, BENCH, "p7_ota_power_cut.py"), started_at="2027-01-05T00:00:00Z", rig=rig, firmware=None, parameters=parameters, summary={},
                                         proposed_bar={}, verdict="pass", records_dir=root, raw_tables={"cuts": (["a"], [[1]])})

    def signoff(self, name, doc):
        return self.put(f"native/bench/signoffs/{name}.json", doc)

    def git(self, *args):
        return subprocess.run(["git", "-C", self.repo, "-c", "user.name=t", "-c", "user.email=t@example.org", "-c", "commit.gpgsign=false", *args],
                              capture_output=True, text=True, check=True).stdout.strip()

    def commit(self):
        """What is there now is the state the image was built from."""
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", "built")
        return self.git("rev-parse", "HEAD")

    def signature(self, image):
        return self.private.sign(image, ec.ECDSA(hashes.SHA256())).hex() if self.private else _STUB_DER_HEX

    def sign(self, committed=True, der=None):
        """``committed``: with the tree as it is now committed, and an image built from that."""
        before = self.manifest()
        if committed:
            head = self.commit()
            if before.get("commit") == "0" * 40:
                self.write_manifest(dict(before, commit=head))
        if der is None:
            with open(self.image, "rb") as fh:
                der = self.signature(fh.read())
        result = self.run("--channel", "pilot", "--image", self.image, "--key", self.key, env_extra={"STUB_DER_HEX": der})
        if committed:
            self.write_manifest(before)
        return result

    def releases(self):
        path = os.path.join(self.repo, "native", "firmware", "releases")
        return sorted(os.listdir(path)) if os.path.isdir(path) else []


class PilotGate(unittest.TestCase):
    """No firmware reaches a school before everything holds; a refusal is exit 3, says why, and calls nothing."""

    def refused(self, tree, *names, **kw):
        result = tree.sign(**kw)
        said = result.stdout + result.stderr
        self.assertEqual(result.returncode, 3, said)
        for name in names:
            self.assertIn(name, said)
        self.assertEqual(tree.calls(), [])
        self.assertEqual(tree.releases(), [])

    def test_pilot_refused_without_owner_fw_ci(self):
        tree = _PilotTree(self)
        path = tree.signoff("OWNER-FW-CI-1", OWNER_FW_CI)
        os.remove(path)
        self.refused(tree, "OWNER-FW-CI")
        for name, doc in (("no answer", dict(OWNER_FW_CI, owner_text="")), ("another gate's", dict(OWNER_FW_CI, gate="P7")),
                          ("a field missing", {k: v for k, v in OWNER_FW_CI.items() if k != "date"}), ("no JSON", b"yes")):
            with self.subTest(signoff=name):
                tree.signoff("OWNER-FW-CI-1", doc)
                self.refused(tree, "OWNER-FW-CI")
        tree.signoff("OWNER-FW-CI-1", dict(OWNER_FW_CI, decision="rejected"))
        self.assertEqual(tree.sign().returncode, 0, "asked, not presumed: a no is an answer")

    def test_the_accepted_records_are_there_and_of_this_gate(self):
        """A well-formed name was enough, whatever it named."""
        tree = _PilotTree(self)
        for gate in ("P7", "HIL"):
            folder = tree.record(gate)
            with self.subTest(gate=gate, record="damaged"):
                with open(os.path.join(folder, "raw", "cuts.csv.gz"), "ab") as fh:
                    fh.write(b"x")
                self.refused(tree, f"{gate}: {gate}-20270105-1, which {gate}-1.json names:")
            with self.subTest(gate=gate, record="none"):
                shutil.rmtree(folder)
                self.refused(tree, f"{gate}: {gate}-20270105-1, which {gate}-1.json names:")
            with self.subTest(gate=gate, record="another gate's"):
                tree.signoff(f"{gate}-1", accepted_records(gate, record_ids=["X1-20270105-1"]))
                tree.record(gate, "X1")
                self.refused(tree, f"X1-20270105-1 is a record of X1, not of {gate}")
            tree.record(gate)
            tree.signoff(f"{gate}-1", accepted_records(gate))
        self.assertEqual(tree.sign().returncode, 0)

    def test_the_power_cuts_hold_for_this_very_update(self):
        """P7 is due again when the update's own code changed or what it stands on, and only then."""
        tree = _PilotTree(self)
        for name, add in (("core/dfu.c", b"\nint more;\n"), ("hat_a/main/hal_update.c", b"\nint more;\n"), ("hat_a/partitions.csv", b"more, data, nvs, , 4K,\n"),
                          ("hat_a/sdkconfig.defaults", b"\nCONFIG_MORE=y\n"), ("hat_a/build.sh", None)):
            with self.subTest(changed=name):
                path = f"native/firmware/{name}"
                with open(os.path.join(tree.repo, *path.split("/")), "rb") as fh:
                    was = fh.read()
                new = was + add if add else re.sub(rb"(?m)^(IMAGE_REF=.*@sha256:)[0-9a-f]{4}", rb"\g<1>0000", was)
                self.assertNotEqual(new, was)
                tree.put(path, new)
                self.refused(tree, "P7-20270105-1 was measured on another update", "sitting 6 is due again")
                tree.put(path, was)
        for name, add in (("core/dfu.c", b"\n/* a word more */\n\n// and one\n"), ("hat_a/sdkconfig.defaults", b"\n# why\n"), ("core/another.c", b"int another;\n")):
            with self.subTest(changed_and_no_matter=name):
                tree = _PilotTree(self)
                path, was = os.path.join(tree.repo, "native", "firmware", *name.split("/")), b""
                if os.path.exists(path):
                    with open(path, "rb") as fh:
                        was = fh.read()
                tree.put(f"native/firmware/{name}", was + add)
                result = tree.sign()
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        tree = _PilotTree(self)
        tree.record("P7", update_ground=None)
        self.refused(tree, "was measured on another update")

    def test_pilot_refused_without_the_benches_and_the_freeze(self):
        tree = _PilotTree(self)
        for gate in ("P7", "HIL"):
            path = os.path.join(tree.repo, BENCH, "signoffs", f"{gate}-1.json")
            os.remove(path)
            self.refused(tree, f"{gate}: no ")
            for name, doc in (("a no", accepted_records(gate, decision="rejected")), ("no record named", accepted_records(gate, record_ids=[]))):
                with self.subTest(gate=gate, signoff=name):
                    tree.signoff(f"{gate}-1", doc)
                    self.refused(tree, f"{gate}: no ")
            tree.signoff(f"{gate}-1", accepted_records(gate))
            tree.signoff(f"{gate}-10", accepted_records(gate, decision="rejected"))
            tree.signoff(f"{gate}-9", accepted_records(gate))
            self.refused(tree, f"{gate}: no ")                      # the last word counts, and 10 comes after 9
            tree.signoff(f"{gate}-11", accepted_records(gate, decision="changed"))
        frozen = "native/firmware/core/generated/bp_msgs.h"
        tree.put(frozen, b"#define BP_PROTOCOL_FROZEN 0\n")
        self.refused(tree, "the protocol: the protocol's version is not frozen")
        tree.put(frozen, b"#define BP_PROTOCOL_FROZEN 1\n")
        os.remove(os.path.join(tree.repo, "native", "protocol", "FROZEN-DFU.json"))
        self.refused(tree, "FROZEN-DFU.json")
        tree.put("native/protocol/FROZEN-DFU.json", {})
        self.assertEqual(tree.sign().returncode, 0)

    def test_what_is_read_is_what_was_committed(self):
        """The checker's attacks: a condition met in this checkout alone, by a file nobody else has."""
        waiting = [{"constant": "X_WAITS", "file": "a", "value": 1, "why": "nobody measured it", "bench": "X1"}]
        listed, signoff = "native/bench/unmeasured.json", os.path.join("native", "bench", "signoffs", "OWNER-FW-CI-1.json")

        def emptied(tree):
            tree.put(listed, b"[]")

        def linked(tree):
            os.remove(os.path.join(tree.repo, listed))
            with open(os.path.join(tree.root, "empty.json"), "w", encoding="utf-8") as fh:
                fh.write("[]")
            os.symlink(os.path.join(tree.root, "empty.json"), os.path.join(tree.repo, listed))

        def hidden(flag):
            def do(tree):
                tree.git("update-index", flag, listed)
                emptied(tree)
            return do

        def excluded(tree):
            with open(os.path.join(tree.repo, ".git", "info", "exclude"), "a", encoding="utf-8") as fh:
                fh.write("native/bench/signoffs/\n")
            tree.signoff("OWNER-FW-CI-1", dict(OWNER_FW_CI, owner_text="x"))
        for name, change, want in (
                ("emptied by hand", emptied, "native/bench/unmeasured.json"), ("a link to an empty list", linked, "native/bench/unmeasured.json"),
                ("changed, and git told to assume it is not", hidden("--assume-unchanged"), "told not to look"),
                ("changed, and git told to skip it", hidden("--skip-worktree"), "told not to look"),
                ("a sign-off nobody committed", lambda tree: tree.signoff("OWNER-FW-CI-1", OWNER_FW_CI), "?? native/bench/signoffs/OWNER-FW-CI-1.json"),
                ("a sign-off git ignores", excluded, "ignored by git: native/bench/signoffs/OWNER-FW-CI-1.json")):
            with self.subTest(change=name):
                tree = _PilotTree(self)
                if "sign-off" in name:
                    os.remove(os.path.join(tree.repo, signoff))
                else:
                    tree.put(listed, waiting)
                tree.write_manifest(dict(tree.manifest(), commit=tree.commit()))
                self.refused(tree, "OWNER-FW-CI" if "sign-off" in name else "X_WAITS", committed=False)
                change(tree)
                self.refused(tree, "not as it was committed", want, committed=False)
        with self.subTest(change="a committed link out of the checkout"):
            tree = _PilotTree(self)
            linked(tree)
            self.refused(tree, "a link out of the checkout: native/bench/unmeasured.json")

    def test_the_image_is_built_from_the_commit_that_is_checked_out(self):
        tree = _PilotTree(self)
        good = tree.manifest()
        first = tree.commit()
        for name, commit in (("one nobody has", "1" * 40), ("an older one", first)):
            with self.subTest(commit=name):
                if commit == first:
                    tree.put("native/bench/notes.md", b"later")
                tree.write_manifest(dict(good, commit=commit))
                self.refused(tree, "this checkout stands on")
        tree.write_manifest(good)
        self.assertEqual(tree.sign().returncode, 0)

    def test_a_build_that_lands_while_openssl_waits_changes_nothing(self):
        _need_crypto(self)
        tree = _PilotTree(self)
        with open(tree.image, "rb") as fh:
            good = fh.read()
        other = good[:-5] + bytes([good[-5] ^ 0xFF]) + good[-4:]
        tree.write_manifest(dict(tree.manifest(), commit=tree.commit()))
        stub = os.path.join(tree.stubs, "openssl")
        with open(stub, encoding="utf-8") as fh:
            text = fh.read()
        waits = f"""if name == "openssl":
    with open({tree.image!r}, "wb") as fh:
        fh.write(bytes.fromhex({other.hex()!r}))
    with open({tree.manifest_path!r}, "w") as fh:
        json.dump({dict(tree.manifest(), app_sha256=hashlib.sha256(other).hexdigest(), qemu_board="fail")!r}, fh)
"""
        with open(stub, "w", encoding="utf-8") as fh:
            fh.write(text.replace('if name == "openssl":\n', waits, 1))
        result = tree.sign(committed=False, der=tree.signature(good))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        with open(tree.image, "rb") as fh:
            self.assertEqual(fh.read(), other, "the other build did land")
        with open(os.path.join(tree.repo, "native", "firmware", "releases", "7", "SIGNED-MANIFEST.json"), encoding="utf-8") as fh:
            self.assertEqual(json.load(fh)["unsigned_sha256"], hashlib.sha256(good).hexdigest())
        with open(os.path.join(tree.repo, "native", "firmware", "hat_a", "build", "release", "edubotics-hat_a-prod-b7.bin"), "rb") as fh:
            self.assertEqual(fh.read(len(good)), good)

    def test_a_number_that_would_lock_every_board_out(self):
        for before, build, signs in ((None, 7, True), (None, 101, False), ("6", 107, False), ("1", 101, True), ("6", 2_000_000_000, False)):
            with self.subTest(before=before, build=build):
                tree = _PilotTree(self)
                if before:
                    tree.put(f"native/firmware/releases/{before}/SIGNED-MANIFEST.json", {})
                with open(tree.image, "rb") as fh:
                    image = bytearray(fh.read())
                image[292:296] = build.to_bytes(4, "little")
                with open(tree.image, "wb") as fh:
                    fh.write(image)
                tree.write_manifest(dict(tree.manifest(), build_number=build, app_sha256=hashlib.sha256(image).hexdigest()))
                if signs:
                    self.assertEqual(tree.sign().returncode, 0)
                else:
                    result = tree.sign()
                    self.assertEqual((result.returncode, tree.calls()), (3, []), result.stderr)
                    self.assertIn("more than 100 above the last one", result.stderr)

    def test_a_number_signed_on_another_branch_or_in_another_worktree(self):
        for name in ("a branch", "a worktree"):
            with self.subTest(signed_in=name):
                tree = _PilotTree(self)
                tree.commit()
                if name == "a branch":
                    main = tree.git("rev-parse", "--abbrev-ref", "HEAD")
                    tree.git("checkout", "-q", "-b", "other")
                    tree.put("native/firmware/releases/8/SIGNED-MANIFEST.json", {})
                    tree.commit()
                    tree.git("checkout", "-q", main)
                else:
                    other = os.path.join(tree.root, "other")
                    tree.git("worktree", "add", "-q", "--detach", other)
                    os.makedirs(os.path.join(other, "native", "firmware", "releases", "8"))     # not committed yet
                self.assertEqual(tree.releases(), [])
                self.refused(tree, "is not newer than every firmware released before ([8])")

    def test_pilot_refused_while_a_value_waits_for_a_bench(self):
        tree = _PilotTree(self)
        entry = {"constant": "X_WAITS", "file": "a", "value": 1, "why": "nobody measured it", "bench": "X1"}
        for name, listed in (("one left", [entry]), ("no list", {}), ("no JSON", b"")):
            with self.subTest(listed=name):
                tree.put("native/bench/unmeasured.json", listed)
                self.refused(tree, "unmeasured values", *(["X_WAITS"] if name == "one left" else []))
        os.remove(os.path.join(tree.repo, BENCH, "unmeasured.json"))
        self.refused(tree, "unmeasured values")

    def test_this_checkout_signs_no_pilot_today(self):
        """The real list is not empty: whoever empties it changes this line, with the bench records in hand."""
        import pilot_gate
        left = pilot_gate.problems(_REPO)
        self.assertEqual({text.split(":")[0] for text in left}, {"unmeasured values", "P7", "HIL", "the protocol"}, left)

    def test_pilot_refused_unless_repro_map_and_qemu_passed(self):
        tree = _PilotTree(self)
        good = tree.manifest()
        for field, value in (("repro", "not_checked"), ("repro", "differs"), ("map_check", "fail"), ("map_check", "not_checked"),
                             ("qemu_vectors", "not_checked"), ("qemu_vectors", "fail"), ("qemu_board", "not_checked"),
                             ("qemu_board", "fail"), ("qemu_board", None), ("key_check", "fail"), ("config_check", "fail"),
                             ("variant", "bench"), ("key_kind", "scratch"), ("key_kind", "bench"), ("key", "f" * 64),
                             ("authority_key", "f" * 64), ("authority_key", None), ("app_sha256", "0" * 64),
                             ("commit", "0" * 40 + "-dirty"), ("commit", "f" * 40), ("build_number", 8), ("build_number", "7")):
            with self.subTest(field=field, value=value):
                tree.write_manifest({k: v for k, v in dict(good, **{field: value}).items() if v is not None})
                self.refused(tree)
        tree.write_manifest(good)
        for name in ("release_pub.pem", "provision_authority_pub.pem"):
            with self.subTest(not_committed=name):
                path = os.path.join(tree.repo, "native", "firmware", "keys", name)
                with open(path, "rb") as fh:
                    kept = fh.read()
                os.remove(path)
                self.refused(tree, name)
                tree.put(f"native/firmware/keys/{name}", kept)
        self.assertEqual(tree.sign().returncode, 0, "the same tree, whole")

    def test_pilot_refused_on_a_lower_build(self):
        for before in ("7", "8", "12"):
            with self.subTest(released=before):
                tree = _PilotTree(self)
                tree.put(f"native/firmware/releases/{before}/SIGNED-MANIFEST.json", {})
                result = tree.sign()
                self.assertEqual((result.returncode, tree.calls()), (3, []), result.stderr)
                self.assertIn("newer", result.stderr)
        tree = _PilotTree(self)
        tree.put("native/firmware/releases/6/SIGNED-MANIFEST.json", {})
        self.assertEqual(tree.sign().returncode, 0)

    def test_bench_needs_none_of_the_gates(self):
        tree = _Tree(self, pem=_a_public_pem())
        result = tree.run("--channel", "bench", "--image", tree.image, "--key", tree.key)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_a_part_adds_its_own_condition(self):
        """How: one line in ``pilot_gate.PILOT_CONDITIONS``. The example is a value that opens a lock by the name of its bench record:
        only a name the owner signed off counts, never just any text."""
        import pilot_gate
        tree = _PilotTree(self)

        def fit_is_signed_off(root):
            with open(os.path.join(root, "native", "fit.json"), encoding="utf-8") as fh:
                name = json.load(fh)
            return [] if pilot_gate.signed_off(root, name) else [f"the fit names {name!r}, which is no signed-off bench record"]

        conditions = pilot_gate.PILOT_CONDITIONS + (("the fit", fit_is_signed_off),)
        self.assertEqual(pilot_gate.problems(tree.repo), [])
        self.assertEqual(len(pilot_gate.problems(tree.repo, conditions)), 1, "a condition that cannot be read is not met")
        tree.signoff("B6-1", dict(OWNER_FW_CI, gate="B6", record_ids=["B6-20270105-2"]))
        tree.signoff("B6-2", dict(OWNER_FW_CI, gate="B6", record_ids=["B6-20270106-1"], decision="rejected"))
        for name, holds in ((None, False), ("", False), ("todo", False), ("B6-20270105-1", False), ("B6-20270106-1", False),
                            ("B6-20270105-2", True)):
            with self.subTest(names=name):
                tree.put("native/fit.json", name)
                left = pilot_gate.problems(tree.repo, conditions)
                self.assertEqual(left == [], holds, left)
                self.assertTrue(all(text.startswith("the fit: ") for text in left))

    def test_every_condition_is_asked_by_the_script(self):
        """The list the script reads is the list: one more line there, and it refuses."""
        tree = _PilotTree(self)
        path = os.path.join(tree.repo, "native", "firmware", "hat_a", "tools", "pilot_gate.py")
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        line = '    ("unmeasured values", nothing_unmeasured),\n'
        self.assertEqual(text.count(line), 1)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text.replace(line, line + '    ("one more", lambda root: ["not yet"]),\n'))
        self.refused(tree, "one more: not yet")

    def test_pilot_writes_the_manifest_C_reads(self):
        _need_crypto(self)
        from edubotics_boardproto import fwcheck
        tree = _PilotTree(self)
        result = tree.sign()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(tree.releases(), ["7"])
        folder = os.path.join(tree.repo, "native", "firmware", "releases", "7")
        self.assertEqual(os.listdir(folder), ["SIGNED-MANIFEST.json"])
        with open(os.path.join(folder, "SIGNED-MANIFEST.json"), encoding="utf-8") as fh:
            manifest = json.load(fh)
        self.assertEqual((manifest["release_tag"], manifest["asset_name"]), ("hat-a-fw-b7", "edubotics-hat_a-prod-b7.bin"))
        kept = os.path.join(tree.repo, "native", "firmware", "hat_a", "build", "release", manifest["asset_name"])
        with open(kept, "rb") as fh:
            signed = fh.read()
        self.assertEqual(manifest["signed_size"], os.path.getsize(tree.image) + 68)
        self.assertEqual(fwcheck.verify_signed_image(signed, manifest, tree.pem, 1)["build_number"], 7)
        checked = [call for call in tree.calls() if "/in/fwcheck.py" in call]
        self.assertEqual(len(checked), 1, "the script asks the installer's check too")
        # the owner's upload: the command, again, and the file goes only when he says so
        self.assertIn("gh release create hat-a-fw-b7 --repo ", result.stdout)
        self.assertNotIn(tree.key, result.stdout + result.stderr)
        again = tree.run("--print-upload", "7")
        self.assertEqual(again.returncode, 0, again.stderr)
        self.assertRegex(again.stdout, r'--latest=false --title "HAT \(A\) firmware b7" "/[^"]+/build/release/edubotics-hat_a-prod-b7\.bin"\n$')
        self.assertEqual(tree.sign().returncode, 3, "one build number is signed once")
        self.assertEqual(tree.sign(committed=False).returncode, 3)
        self.assertEqual(tree.run("--upload-done", "8").returncode, 3)
        self.assertTrue(os.path.exists(kept))
        self.assertEqual(tree.run("--upload-done", "7").returncode, 0)
        self.assertFalse(os.path.exists(kept))
        self.assertEqual(tree.run("--print-upload", "7").returncode, 3, "the file is gone")

    def test_a_kept_file_that_changed_is_never_offered(self):
        tree = _PilotTree(self)
        self.assertEqual(tree.sign().returncode, 0)
        with open(os.path.join(tree.repo, "native", "firmware", "hat_a", "build", "release", "edubotics-hat_a-prod-b7.bin"), "ab") as fh:
            fh.write(b"x")
        result = tree.run("--print-upload", "7")
        self.assertEqual(result.returncode, 3, result.stdout)
        self.assertNotIn("gh release", result.stdout)

    def test_no_ci_run_signs_a_pilot(self):
        tree = _PilotTree(self)
        result = tree.run("--channel", "pilot", "--image", tree.image, "--key", tree.key, env_extra={"CI": "true"})
        self.assertEqual((result.returncode, tree.calls()), (2, []))


class ReleasesLayout(unittest.TestCase):
    def test_every_committed_manifest(self):
        """native/firmware/releases/ holds one SIGNED-MANIFEST.json for each number and nothing else."""
        from edubotics_boardproto import fwcheck
        firmware = os.path.join(_REPO, "native", "firmware")
        folder = os.path.join(firmware, "releases")
        for name in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
            with self.subTest(release=name):
                self.assertRegex(name, r"^[1-9][0-9]*$")
                self.assertEqual(os.listdir(os.path.join(folder, name)), ["SIGNED-MANIFEST.json"])
                with open(os.path.join(folder, name, "SIGNED-MANIFEST.json"), encoding="utf-8") as fh:
                    manifest = json.load(fh)
                self.assertEqual(set(manifest), fwcheck.KEYS)
                self.assertEqual(manifest["build_number"], int(name))
                with open(os.path.join(firmware, "keys", "release_pub.pem"), "rb") as fh:
                    self.assertEqual(manifest["key_sha256"], fwcheck.key_sha256(fh.read()))

    def test_the_two_names_are_one(self):
        """fwsign.py derives them without the protocol package."""
        import fwsign
        from edubotics_boardproto import fwcheck
        self.assertEqual((fwsign.tag(7), fwsign.asset(7)), (fwcheck.release_tag(7), fwcheck.asset_name(7)))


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
