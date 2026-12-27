# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The HAT (A) build's checks and key rules (spec B, B03 acceptance 4 and the keys of appendix §8).

The container build itself runs locally (build.sh, Docker, owner Q-B1). Here: the pure checks it
runs inside the image (``tools/fwbuild.py``: radio libraries in the map, where the compiled key
lives, the image description at offset 288, the resolved configuration, the QEMU vector comparison)
on synthetic inputs, and ``build.sh``'s key refusals on a temporary copy of the tree with a stub
``docker`` that records what the container would see.
"""

from __future__ import annotations

import base64
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_HAT = os.path.join(_REPO, "native", "firmware", "hat_a")
sys.path.insert(0, os.path.join(_HAT, "tools"))

import fwbuild  # noqa: E402

SPKI = bytes.fromhex("3059301306072a8648ce3d020106082a8648ce3d03010703420004")


def _pem(der: bytes, label="PUBLIC KEY") -> bytes:
    body = base64.b64encode(der).decode()
    lines = "\n".join(body[i:i + 64] for i in range(0, len(body), 64))
    return f"-----BEGIN {label}-----\n{lines}\n-----END {label}-----\n".encode()


def _public(seed: int) -> bytes:
    return _pem(SPKI + bytes([seed]) * 64)


class KeyFile(unittest.TestCase):
    def test_the_compiled_key_is_the_raw_point(self):
        pem = _public(7)
        self.assertEqual(fwbuild.key_raw(pem), bytes([7]) * 64)
        self.assertEqual(len(fwbuild.key_fingerprint(pem)), 64)

    def test_anything_but_a_p256_public_key_is_refused(self):
        refused = {
            "private": _pem(SPKI + bytes(64), "EC " + "PRIV" + "ATE KEY"),
            "short": _pem(SPKI + bytes(63)),
            "other_curve": _pem(bytes.fromhex("3076301006072a8648ce3d020106052b81040022036200") + bytes(97)),
            "two_blocks": _public(1) + _public(2),
            "not_pem": b"hello",
        }
        for name, pem in refused.items():
            with self.subTest(case=name):
                with self.assertRaises(ValueError):
                    fwbuild.key_fingerprint(pem)

    def test_key_locations_find_the_raw_point_only_where_it_is(self):
        pem = _public(9)
        app = b"\x00" * 100 + bytes([9]) * 64 + b"\x00" * 100
        bootloader = b"\x00" * 50 + pem + b"\x00" * 50  # the PEM text is not what the verifier reads
        self.assertEqual(fwbuild.key_locations(pem, app, bootloader), {"app": 1, "bootloader": 0})
        self.assertEqual(fwbuild.key_locations(pem, app, app), {"app": 1, "bootloader": 1})


class MapCheck(unittest.TestCase):
    def test_radio_library_members_are_counted(self):
        text = "\n".join([
            "Archive member included to satisfy reference by file (symbol)",
            "/opt/esp/x/libpp.a(pp.o)  esp-idf/esp_wifi/libesp_wifi.a(wifi_init.c.obj) (pp_init)",
            " .text.ppTask   0x400d1234  0x20 /opt/esp/x/libpp.a(pp.o)",
            "/opt/esp/x/libwpa_supplicant.a(wpa.c.obj)",
            "/opt/esp/x/libbtdm_app.a(btdm.o)",
            "/opt/esp/x/libphy.a(phy_init.o)",
            "/opt/esp/x/libnet80211.a(ieee80211.o)",
            "/opt/esp/x/libcoexist.a(coexist.o)",
            "/opt/esp/x/libpthread.a(pthread.c.obj)",
            "/opt/esp/x/libppp.a(x.o)",
        ])
        counts = fwbuild.map_radio_sections(text)
        self.assertEqual(counts, {"libnet80211": 1, "libpp": 2, "libcoexist": 1, "libbtdm": 1, "libwpa": 1,
                                  "libphy": 1})
        self.assertEqual(sum(fwbuild.map_radio_sections("libpthread.a(p.o)\nlibppp.a(x.o)\n").values()), 0)


class ImageDescription(unittest.TestCase):
    def image(self, version="b7-diag", magic=b"EDBD", build=7, variant=3, board=1, pmin=1, pmax=1):
        data = bytearray(400)
        data[32:36] = (0xABCD5432).to_bytes(4, "little")
        data[48:48 + len(version)] = version.encode()
        data[288:304] = magic + build.to_bytes(4, "little") + bytes([variant, board, pmin, pmax]) + bytes(4)
        return bytes(data)

    def test_a_good_description(self):
        desc = fwbuild.image_description(self.image())
        self.assertEqual(desc["magic"], "EDBD")
        self.assertEqual(fwbuild.description_problems(desc, "diag", 7), [])

    def test_every_field_is_judged(self):
        cases = {"magic": dict(magic=b"XXXX"), "build": dict(build=8), "variant": dict(variant=1),
                 "board": dict(board=2), "proto": dict(pmin=2, pmax=1), "version": dict(version="b7-prod")}
        for name, change in cases.items():
            with self.subTest(case=name):
                desc = fwbuild.image_description(self.image(**change))
                self.assertTrue(fwbuild.description_problems(desc, "diag", 7))


class ResolvedConfig(unittest.TestCase):
    GOOD = """CONFIG_BOOTLOADER_APP_ROLLBACK_ENABLE=y
CONFIG_SECURE_SIGNED_APPS_NO_SECURE_BOOT=y
CONFIG_SECURE_SIGNED_APPS_ECDSA_SCHEME=y
CONFIG_SECURE_SIGNED_ON_UPDATE_NO_SECURE_BOOT=y
# CONFIG_SECURE_SIGNED_ON_BOOT_NO_SECURE_BOOT is not set
# CONFIG_SECURE_BOOT is not set
CONFIG_ESP_CONSOLE_NONE=y
CONFIG_APP_REPRODUCIBLE_BUILD=y
CONFIG_BP_VARIANT=3
CONFIG_ESP32_REV_MIN_FULL=0
"""

    def test_the_good_configuration(self):
        self.assertEqual(fwbuild.resolved_config_problems(fwbuild.parse_sdkconfig(self.GOOD), "diag"), [])

    def test_each_problem_is_found(self):
        bad = {
            "on_boot": self.GOOD.replace("# CONFIG_SECURE_SIGNED_ON_BOOT_NO_SECURE_BOOT is not set",
                                         "CONFIG_SECURE_SIGNED_ON_BOOT_NO_SECURE_BOOT=y"),
            "secure_boot": self.GOOD + "CONFIG_SECURE_BOOT=y\n",
            "flash_enc": self.GOOD + "CONFIG_SECURE_FLASH_ENC_ENABLED=y\n",
            "anti_rollback": self.GOOD + "CONFIG_BOOTLOADER_APP_ANTI_ROLLBACK=y\n",
            "rom_dl": self.GOOD + "CONFIG_SECURE_UART_ROM_DL_MODE_ENABLED=y\n",
            "rom_console": self.GOOD + "CONFIG_ESP32_DISABLE_BASIC_ROM_CONSOLE=y\n",
            "no_rollback": self.GOOD.replace("CONFIG_BOOTLOADER_APP_ROLLBACK_ENABLE=y", ""),
            "variant": self.GOOD.replace("CONFIG_BP_VARIANT=3", "CONFIG_BP_VARIANT=1"),
            "rev_min": self.GOOD.replace("CONFIG_ESP32_REV_MIN_FULL=0", "CONFIG_ESP32_REV_MIN_FULL=300"),
            "bt": self.GOOD + "CONFIG_BT_ENABLED=y\n",
        }
        for name, text in bad.items():
            with self.subTest(case=name):
                self.assertTrue(fwbuild.resolved_config_problems(fwbuild.parse_sdkconfig(text), "diag"))


class Atomics(unittest.TestCase):
    def test_an_atomics_library_call_of_the_core_is_a_problem(self):
        clean = "board.c.obj:\n00000000 T bp_board_init\n         U memcpy\n"
        self.assertEqual(fwbuild.atomics_problems(clean), [])
        self.assertEqual(fwbuild.atomics_problems(clean + "         U __atomic_exchange_4\n         U __sync_synchronize\n"),
                         ["the core calls __atomic_exchange_4", "the core calls __sync_synchronize"])


class QemuHooks(unittest.TestCase):
    """The copy that hangs and crashes the tasks is made by exact edits of the HAL: an edit whose place is gone
    would otherwise show only when somebody runs --qemu-board."""

    def project(self):
        root = tempfile.mkdtemp(prefix="hooked_")
        self.addCleanup(shutil.rmtree, root, True)
        shutil.copytree(os.path.join(_HAT, "main"), os.path.join(root, "main"))
        shutil.copytree(os.path.join(_REPO, "native", "firmware", "core"), os.path.join(root, "components", "bp_core", "core"))
        return root

    def test_every_edit_still_finds_its_place(self):
        proj = self.project()
        with mock.patch.object(fwbuild, "SRC", os.path.join(_REPO, "native")):
            fwbuild.add_hooks(proj)
        with open(os.path.join(proj, "main", "hal_bus.c"), encoding="utf-8") as fh:
            self.assertIn("qemu_bus_hook();", fh.read())
        self.assertTrue(os.path.exists(os.path.join(proj, "main", "qemu_hooks.c")))
        # and the image that ships has none of it
        for name in os.listdir(os.path.join(_HAT, "main")):
            with open(os.path.join(_HAT, "main", name), encoding="utf-8") as fh:
                self.assertNotIn("qemu", fh.read().lower(), name)

    def test_a_place_that_is_gone_is_an_error(self):
        proj = self.project()
        path = os.path.join(proj, "main", "hal_bus.c")
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text.replace("bp_board_bus_tick(board);", "bp_board_bus_tick( board );"))
        with mock.patch.object(fwbuild, "SRC", os.path.join(_REPO, "native")):
            with self.assertRaises((SystemExit, ValueError, RuntimeError)):
                fwbuild.add_hooks(proj)


class VectorComparison(unittest.TestCase):
    BOARD = """QEMU-VECTORS begin
family=fbus cases=636 mismatches=0 hash=32c49ee0
rc fbus 0
family=probe cases=7877 mismatches=0 hash=1148e13c
family=probe_servo cases=47262 mismatches=0 hash=70ba71f5
rc probe 0
family=sm_decode cases=196608 mismatches=0 hash=57ba1dc5
rc sm_decode 0
unit: 0 failures
rc unit 0
char_min=0 sizeof_long=4 variant=0 mutant=0
rc info 0
"""
    FILES = {"fbus": {"count": 636, "hash": "32c49ee0"},
             "probe": {"count": 7877, "hash": "1148e13c", "servo_hash": "70ba71f5"}}

    def compare(self, board_text, host_text=None, files=None):
        board = fwbuild.parse_vector_run(board_text)
        host = fwbuild.parse_vector_run(self.BOARD if host_text is None else host_text)
        return fwbuild.compare_vector_runs(board, host, self.FILES if files is None else files)

    def test_equal_runs_pass(self):
        self.assertEqual(self.compare(self.BOARD), [])
        self.assertEqual(fwbuild.parse_vector_run(self.BOARD)["info"], "char_min=0 sizeof_long=4")

    def test_each_difference_fails(self):
        cases = {
            "file_hash": self.BOARD.replace("hash=32c49ee0", "hash=32c49ee1"),
            "servo_hash": self.BOARD.replace("hash=70ba71f5", "hash=00000000"),
            "mismatches": self.BOARD.replace("mismatches=0 hash=57ba1dc5", "mismatches=3 hash=57ba1dc5"),
            "count": self.BOARD.replace("cases=636", "cases=635"),
            "missing_family": self.BOARD.replace("family=fbus cases=636 mismatches=0 hash=32c49ee0\n", ""),
            "unit": self.BOARD.replace("unit: 0 failures", "unit: 1 failures"),
            "rc": self.BOARD.replace("rc sm_decode 0", "rc sm_decode 2"),
            "nothing": "boot log only\n",
        }
        for name, text in cases.items():
            with self.subTest(case=name):
                self.assertTrue(self.compare(text))
        # A family without a vector file is held to the host runner's hash.
        self.assertTrue(self.compare(self.BOARD, host_text=self.BOARD.replace("hash=57ba1dc5", "hash=57ba1dc6")))


class BuildScriptKeys(unittest.TestCase):
    """build.sh's key rules, on a temporary copy of the tree with a stub docker."""

    STUB = r'''#!/usr/bin/env python3
import json, os, sys
args = sys.argv[1:]
seen = {}
for i, a in enumerate(args):
    if a == "-v":
        host, cpath = args[i + 1].split(":")[:2]
        if os.path.isfile(host):
            seen[cpath] = open(host, "rb").read().decode("latin-1")
        else:
            seen[cpath] = sorted(os.listdir(host)) if os.path.isdir(host) else None
with open(os.environ["STUB_LOG"], "a", encoding="utf-8") as fh:
    fh.write(json.dumps({"argv": args, "seen": seen}) + "\n")
'''

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="buildtree_")
        self.addCleanup(shutil.rmtree, self.root, True)
        self.repo = os.path.join(self.root, "repo")
        hat = os.path.join(self.repo, "native", "firmware", "hat_a")
        os.makedirs(hat)
        for name in ("build.sh", "keypath.sh", "BUILD_NUMBER"):
            shutil.copy2(os.path.join(_HAT, name), os.path.join(hat, name))
        subprocess.run(["git", "init", "-q", self.repo], check=True)
        subprocess.run(["git", "-C", self.repo, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q",
                        "--allow-empty", "-m", "x"], check=True)
        self.script = os.path.join(hat, "build.sh")
        self.stubs = os.path.join(self.root, "stubs")
        os.makedirs(self.stubs)
        stub = os.path.join(self.stubs, "docker")
        with open(stub, "w", encoding="utf-8") as fh:
            fh.write(self.STUB)
        os.chmod(stub, os.stat(stub).st_mode | stat.S_IXUSR)
        self.log = os.path.join(self.root, "docker.jsonl")
        self.outside = os.path.join(self.root, "medium")
        os.makedirs(self.outside)

    def run_build(self, *args):
        env = dict(os.environ)
        env["PATH"] = self.stubs + os.pathsep + env.get("PATH", "")
        env["STUB_LOG"] = self.log
        env["TMPDIR"] = self.outside
        return subprocess.run(["bash", self.script, *args], capture_output=True, text=True, env=env, timeout=120)

    def calls(self):
        if not os.path.exists(self.log):
            return []
        with open(self.log, encoding="utf-8") as fh:
            return [json.loads(line) for line in fh]

    def write(self, path, data: bytes):
        with open(path, "wb") as fh:
            fh.write(data)
        return path

    def test_refusals_before_docker(self):
        bench_inside = self.write(os.path.join(self.repo, "bench_pub.pem"), _public(3))
        bench_outside = self.write(os.path.join(self.outside, "bench_pub.pem"), _public(3))
        private = self.write(os.path.join(self.outside, "key.pem"), _pem(SPKI + bytes(64), "EC " + "PRIV" + "ATE KEY"))
        cases = {
            "no variant": [],
            "bad variant": ["--variant", "release"],
            "bench without a key": ["--variant", "bench"],
            "bench key for prod": ["--variant", "prod", "--bench-key", bench_outside],
            "no release key yet": ["--variant", "prod"],
            "a bench key inside the tree": ["--variant", "bench", "--bench-key", bench_inside],
            "a private key": ["--variant", "bench", "--bench-key", private],
            "both kinds": ["--variant", "bench", "--scratch-key", "--bench-key", bench_outside],
            "unknown option": ["--variant", "diag", "--scratch-key", "--sign"],
            "another acceleration for prod": ["--variant", "prod", "--scratch-key", "--acceleration", "254"],
            "another acceleration for diag": ["--variant", "diag", "--scratch-key", "--acceleration", "0"],
            "the tracker for prod": ["--variant", "prod", "--scratch-key", "--tracker"],
            "an acceleration the register has not": ["--variant", "bench", "--scratch-key", "--acceleration", "255"],
            "an acceleration that is no number": ["--variant", "bench", "--scratch-key", "--acceleration", "fast"],
            "an acceleration left out": ["--variant", "bench", "--scratch-key", "--acceleration"],
            "a failing self-test for prod": ["--variant", "prod", "--scratch-key", "--fail-self-test"],
            "power cuts that are no number": ["--variant", "prod", "--scratch-key", "--qemu-board", "--update-cuts", "many"],
        }
        for name, args in cases.items():
            with self.subTest(case=name):
                result = self.run_build(*args)
                self.assertNotEqual(result.returncode, 0, result.stderr)
                self.assertEqual(self.calls(), [])

    def test_a_scratch_key_never_writes_a_private_half(self):
        if shutil.which("openssl") is None:
            self.skipTest("no openssl")
        result = self.run_build("--variant", "diag", "--scratch-key", "--check-key")
        self.assertEqual(result.returncode, 0, result.stderr)
        (call,) = self.calls()
        mounts = {spec.split(":")[1]: spec for i, spec in enumerate(call["argv"]) if i and call["argv"][i - 1] == "-v"}
        keys = ("/key/verification_pub.pem", "/key/authority_pub.pem")
        self.assertEqual(set(mounts), {"/src/native", *keys, "/out"})
        self.assertTrue(mounts["/src/native"].endswith(":ro"))
        for key in keys:
            self.assertTrue(mounts[key].endswith(":ro"))
            self.assertIn("BEGIN PUBLIC KEY", call["seen"][key])
            self.assertNotIn("PRIV" + "ATE", call["seen"][key])
        self.assertNotEqual(*(call["seen"][key] for key in keys), "one key for the updates and the provisioning gate")
        self.assertIn("espressif/idf@sha256:2b4f966c37eaedc19542b0637a5f850b2eff9478d8e858192aa0073d92c2dc91",
                      call["argv"])
        args = call["argv"][call["argv"].index("/src/native/firmware/hat_a/tools/fwbuild.py") + 1:]
        self.assertEqual(args[args.index("--key-kind") + 1], "scratch")
        self.assertIn("--check-key", args)
        # The scratch key's temporary folder is gone, and nothing private was ever written there.
        self.assertEqual(os.listdir(self.outside), [])

    def test_the_bench_image_takes_its_acceleration_and_tracker(self):
        if shutil.which("openssl") is None:
            self.skipTest("no openssl")
        result = self.run_build("--variant", "bench", "--scratch-key", "--acceleration", "254", "--tracker")
        self.assertEqual(result.returncode, 0, result.stderr)
        argv = self.calls()[0]["argv"]
        self.assertEqual(argv[argv.index("--acceleration") + 1], "254")
        self.assertIn("--tracker", argv)

    def test_the_images_name_says_what_was_chosen_and_fits_the_wire(self):
        self.assertEqual([fwbuild.version_name(*a) for a in (("prod", None, False), ("bench", None, False),
                                                            ("bench", 254, False), ("bench", 0, True), ("bench", None, True))],
                         ["prod", "bench", "bench-254", "bench-0t", "bench-t"])
        self.assertEqual(fwbuild.version_name("prod", None, False, hooked=True), "prod-hook", "it lets go of the arm after 20 s")
        for name in (fwbuild.version_name("bench", 254, True), fwbuild.version_name("prod", None, False, hooked=True)):
            self.assertLess(len("b999-" + name), 16, "HELLO_ACK fw_version char[16]")
        self.assertEqual(fwbuild.version_name("bench", fail_self_test=True), "bench-x")

    def test_the_release_key_when_committed(self):
        keys = os.path.join(self.repo, "native", "firmware", "keys")
        os.makedirs(keys)
        self.write(os.path.join(keys, "release_pub.pem"), _public(5))
        result = self.run_build("--variant", "prod")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("provision_authority_pub.pem", result.stderr)
        self.assertEqual(self.calls(), [], "one of the two keys is not enough")
        self.write(os.path.join(keys, "provision_authority_pub.pem"), _public(6))
        result = self.run_build("--variant", "prod")
        self.assertEqual(result.returncode, 0, result.stderr)
        (call,) = self.calls()
        self.assertEqual(call["seen"]["/key/verification_pub.pem"], _public(5).decode())
        self.assertEqual(call["seen"]["/key/authority_pub.pem"], _public(6).decode())
        args = call["argv"]
        self.assertEqual(args[args.index("--key-kind") + 1], "release")


class AFailedStepSaysWhy(unittest.TestCase):
    def test_the_compilers_errors_come_before_the_logs_tail(self):
        """A compile error stands thousands of lines above the end of idf.py's log, and CI shows only what is printed."""
        out = tempfile.mkdtemp(prefix="fwbuild_out_")
        self.addCleanup(shutil.rmtree, out, True)
        os.makedirs(os.path.join(out, "logs"))
        script = "print('core/x.c:3:2: err' + 'or: the reason'); print('a line of ninja\\n' * 2000); raise SystemExit(2)"
        with mock.patch.object(fwbuild, "OUT", out), self.assertRaises(SystemExit) as stopped:
            fwbuild.run([sys.executable, "-c", script], "x.log")
        self.assertIn("exit 2", str(stopped.exception))
        self.assertIn("core/x.c:3:2: error: the reason", str(stopped.exception))
        self.assertIn("a line of ninja", str(stopped.exception))

if __name__ == "__main__":
    unittest.main()
