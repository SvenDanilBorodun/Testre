# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Build and check the HAT (A) firmware inside the digest-pinned ESP-IDF image (spec B, B03).

``build.sh`` runs this in the container with the repository's ``native/`` mounted read-only at
``/src/native``, the variant's public key at ``/key/verification_pub.pem``, the provisioning authority's at
``/key/authority_pub.pem`` and the output folder at ``/out``; never run it by hand. It stages the project (the portable core becomes the component
``bp_core``, the key goes in as ``CONFIG_SECURE_BOOT_VERIFICATION_KEY``), builds it, checks the
resolved configuration and the image description always, and on request: two builds at two
container paths compared byte for byte (``--check-repro``), the map file free of radio libraries
(``--map-check``), the public key's PEM text in the app and not in the bootloader (``--check-key``,
the proof that the signature is checked on update only), and the guard vectors on the ESP32 under
the image's QEMU (``--qemu-vectors``), the image itself under QEMU (``--qemu-board``), or only its two flash
images for the app's own processes (``--flash-images``). Every outcome lands in ``/out/BUILD-MANIFEST.json``.

The key is compiled as ESP-IDF's verifier reads it: the raw 64-byte X‖Y of the public point
(``keys/verification_key.bin``). ``CONFIG_SECURE_BOOT_VERIFICATION_KEY`` names "a key file in raw
binary format" and the app's ``esp_secure_boot_verify_ecdsa_signature_block`` refuses any other
length, so a PEM there would build and then refuse every signed update. The public PEM goes to
``/out/verification_pub.pem`` for ``sign_release.sh``.

The checks are pure functions over files (``map_radio_sections``, ``key_locations``,
``image_description``, ``resolved_config_problems``, ``compare_vector_runs``), tested on the host
by ``test_native_hat_a_build.py``. Stdlib only.
"""

from __future__ import annotations

import argparse
import base64
import glob
import hashlib
import json
import os
import random
import re
import shutil
import subprocess
import sys

PROJECT = "edubotics_hat_a"
IMAGE = "espressif/idf@sha256:2b4f966c37eaedc19542b0637a5f850b2eff9478d8e858192aa0073d92c2dc91"
VARIANTS = {"prod": 1, "bench": 2, "diag": 3}
RADIO_LIBS = ("libnet80211", "libpp", "libcoexist", "libbtdm", "libwpa", "libphy")
# A member of one of those archives named in the map file: linked into the image.
RADIO_MEMBER = re.compile(r"(libnet80211|libpp|libcoexist|libbtdm\w*|libwpa\w*|libphy)\.a\(")
# The appendix §8 options that must never be on, and the ones that must be, in the resolved sdkconfig.
FORBIDDEN_ON = ("CONFIG_SECURE_BOOT", "CONFIG_SECURE_BOOT_V2_ENABLED", "CONFIG_SECURE_FLASH_ENC_ENABLED",
                "CONFIG_BOOTLOADER_APP_ANTI_ROLLBACK", "CONFIG_ESP32_DISABLE_BASIC_ROM_CONSOLE",
                "CONFIG_SECURE_SIGNED_ON_BOOT_NO_SECURE_BOOT")
FORBIDDEN_PREFIX_ON = ("CONFIG_SECURE_UART_ROM_DL_MODE_",)
REQUIRED_ON = ("CONFIG_BOOTLOADER_APP_ROLLBACK_ENABLE", "CONFIG_SECURE_SIGNED_APPS_NO_SECURE_BOOT",
               "CONFIG_SECURE_SIGNED_APPS_ECDSA_SCHEME", "CONFIG_SECURE_SIGNED_ON_UPDATE_NO_SECURE_BOOT",
               "CONFIG_ESP_CONSOLE_NONE", "CONFIG_APP_REPRODUCIBLE_BUILD")
# The DER of an uncompressed P-256 SubjectPublicKeyInfo starts with this.
P256_SPKI_PREFIX = bytes.fromhex("3059301306072a8648ce3d020106082a8648ce3d030107034200") + b"\x04"
DESC_OFFSET = 288           # image header 24 + segment header 8 + esp_app_desc_t 256 (appendix §3.6)
APP_DESC_OFFSET = 32        # esp_app_desc_t: magic word, then version at +16
APP_DESC_MAGIC = 0xABCD5432
FAMILY_LINE = re.compile(r"^family=(\S+) cases=(\d+) mismatches=(\d+) hash=([0-9a-f]{8})\s*$", re.M)
UNIT_LINE = re.compile(r"^unit: (\d+) failures\s*$", re.M)
RC_LINE = re.compile(r"^rc (\S+) (-?\d+)\s*$", re.M)
INFO_LINE = re.compile(r"^(char_min=\S+ sizeof_long=\S+)", re.M)
MAX_ERR_LINE = re.compile(r"^(\w+) max_err=(\d+)\s*$", re.M)  # a float family's worst deviation, in its own unit


# ── pure checks (host-tested) ───────────────────────────────────────────────
def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def pem_der(pem: bytes) -> bytes:
    """The DER of a single PUBLIC KEY PEM; ValueError for anything else (a private key above all)."""
    text = pem.decode("ascii")
    if "PRIVATE" in text:
        raise ValueError("a private key: only a public key may be compiled into the firmware")
    lines = [ln.strip() for ln in text.strip().splitlines()]
    if len(lines) < 3 or lines[0] != "-----BEGIN PUBLIC KEY-----" or lines[-1] != "-----END PUBLIC KEY-----":
        raise ValueError("not a single PUBLIC KEY PEM")
    return base64.b64decode("".join(lines[1:-1]), validate=True)


def key_fingerprint(pem: bytes) -> str:
    """sha256 of the DER of a P-256 public key (the BUILD-MANIFEST ``key``, §8.11's ``key_sha256``)."""
    der = pem_der(pem)
    if len(der) != len(P256_SPKI_PREFIX) + 64 or not der.startswith(P256_SPKI_PREFIX):
        raise ValueError("not an uncompressed P-256 public key")
    return hashlib.sha256(der).hexdigest()


def map_radio_sections(map_text: str) -> dict:
    """How often the map names a member of each radio library (0 everywhere = nothing linked)."""
    counts = {lib: 0 for lib in RADIO_LIBS}
    for match in RADIO_MEMBER.finditer(map_text):
        name = match.group(1)
        for lib in RADIO_LIBS:
            if name.startswith(lib):
                counts[lib] += 1
                break
    return counts


def key_raw(pem: bytes) -> bytes:
    """The 64-byte X‖Y of a P-256 public key: what CONFIG_SECURE_BOOT_VERIFICATION_KEY must hold."""
    key_fingerprint(pem)  # a P-256 public key, or ValueError
    return pem_der(pem)[-64:]


def key_locations(pem: bytes, app: bytes, bootloader: bytes) -> dict:
    """How often the compiled key (its raw X‖Y) occurs in the app and in the bootloader."""
    needle = key_raw(pem)
    return {"app": app.count(needle), "bootloader": bootloader.count(needle)}


def image_description(app: bytes) -> dict:
    """esp_app_desc_t's version and bp_image_desc_t at offset 288 (appendix protocol §3.6)."""
    if len(app) < DESC_OFFSET + 16:
        raise ValueError("image too short")
    magic = int.from_bytes(app[APP_DESC_OFFSET:APP_DESC_OFFSET + 4], "little")
    version = app[APP_DESC_OFFSET + 16:APP_DESC_OFFSET + 48].split(b"\0", 1)[0].decode("ascii", "replace")
    d = app[DESC_OFFSET:DESC_OFFSET + 16]
    return {
        "app_desc_magic": magic,
        "version": version,
        "magic": d[0:4].decode("ascii", "replace"),
        "build_number": int.from_bytes(d[4:8], "little"),
        "variant": d[8],
        "board_kind": d[9],
        "proto_min": d[10],
        "proto_max": d[11],
    }


def version_name(variant: str, acceleration=None, tracker: bool = False, fail_self_test: bool = False, hooked: bool = False) -> str:
    """The version after the build number: the variant, and what a bench image was built with ("bench-254t"; "bench-x":
    its self-test fails). One with the emulator's hooks lets go of the arm after 20 s and never calls itself the image that
    ships ("prod-hook")."""
    chosen = ("" if acceleration is None else str(acceleration)) + ("t" if tracker else "") + ("x" if fail_self_test else "") + ("hook" if hooked else "")
    return f"{variant}-{chosen}" if chosen else variant


def description_problems(desc: dict, variant: str, build_number: int, name: str = "") -> list:
    problems = []
    if desc["app_desc_magic"] != APP_DESC_MAGIC:
        problems.append(f"esp_app_desc_t magic {desc['app_desc_magic']:#x}")
    if desc["version"] != f"b{build_number}-{name or variant}":
        problems.append(f"PROJECT_VER {desc['version']!r}")
    if desc["magic"] != "EDBD":
        problems.append(f"no bp_image_desc_t at offset {DESC_OFFSET} (magic {desc['magic']!r})")
    if desc["build_number"] != build_number:
        problems.append(f"image build number {desc['build_number']}")
    if desc["variant"] != VARIANTS[variant]:
        problems.append(f"image variant {desc['variant']}")
    if desc["board_kind"] != 1:
        problems.append(f"board kind {desc['board_kind']}")
    if not 1 <= desc["proto_min"] <= desc["proto_max"]:
        problems.append(f"protocol range {desc['proto_min']}..{desc['proto_max']}")
    return problems


def parse_sdkconfig(text: str) -> dict:
    out = {}
    for line in text.splitlines():
        line = line.strip()
        m = re.match(r"^(CONFIG_[A-Z0-9_]+)=(.*)$", line)
        if m:
            out[m.group(1)] = m.group(2)
        m = re.match(r"^# (CONFIG_[A-Z0-9_]+) is not set$", line)
        if m:
            out[m.group(1)] = "n"
    return out


def resolved_config_problems(cfg: dict, variant: str) -> list:
    problems = []
    for option in FORBIDDEN_ON:
        if cfg.get(option) == "y":
            problems.append(f"{option}=y")
    for option, value in cfg.items():
        if value == "y" and option.startswith(FORBIDDEN_PREFIX_ON):
            problems.append(f"{option}=y")
    for option in REQUIRED_ON:
        if cfg.get(option) != "y":
            problems.append(f"{option} is not y")
    if cfg.get("CONFIG_BP_VARIANT") != str(VARIANTS[variant]):
        problems.append(f"CONFIG_BP_VARIANT={cfg.get('CONFIG_BP_VARIANT')} for {variant}")
    if cfg.get("CONFIG_ESP32_REV_MIN_FULL") not in (None, "0"):
        problems.append(f"CONFIG_ESP32_REV_MIN_FULL={cfg.get('CONFIG_ESP32_REV_MIN_FULL')} (every revision must boot)")
    if variant != "bench" and cfg.get("CONFIG_BT_ENABLED") == "y":
        problems.append("CONFIG_BT_ENABLED=y outside the bench variant")
    return problems


def atomics_problems(nm_text: str) -> list:
    """The core's atomics (core/xcore.h) must be instructions: what ``nm`` of its library still wants from an
    atomics library (which on this chip locks interrupts out) is a problem."""
    return [f"the core calls {name}" for name in sorted(set(re.findall(r"\bU (__(?:atomic|sync)_\w+)", nm_text)))]


def parse_vector_run(text: str) -> dict:
    """{families: {name: (cases, mismatches, hash)}, units: [failures], rcs: {name: rc}, info: str|None, max_err: {name:
    n}}."""
    return {
        "families": {m.group(1): (int(m.group(2)), int(m.group(3)), m.group(4)) for m in FAMILY_LINE.finditer(text)},
        "units": [int(m.group(1)) for m in UNIT_LINE.finditer(text)],
        "rcs": {m.group(1): int(m.group(2)) for m in RC_LINE.finditer(text)},
        "info": (INFO_LINE.search(text).group(1) if INFO_LINE.search(text) else None),
        "max_err": {m.group(1): int(m.group(2)) for m in MAX_ERR_LINE.finditer(text)},
    }


def compare_vector_runs(board: dict, host: dict, files: dict, families: list = ()) -> list:
    """Problems of a QEMU run against the host runner and the vector files ({family: file json}).

    Every family must report 0 mismatches on the board; a family with a file must equal the file's
    hash (the driver's outputs) and count; every family must equal the host runner's hash (the collision
    stop's float families judge their tolerance themselves, their hashes cover what is exact); the unit
    checks (guard_vectors.c's) must report 0 failures; every family must return 0, and each of
    ``families`` must have run."""
    problems = [f"{name}: not run on the board" for name in families if name not in board["rcs"]]
    if not board["families"]:
        problems.append("the board printed no family")
    for name, doc in files.items():
        if name not in board["families"]:
            problems.append(f"{name}: not run on the board")
            continue
        cases, mismatches, digest = board["families"][name]
        if digest != doc["hash"]:
            problems.append(f"{name}: board hash {digest} != file {doc['hash']}")
        if cases != doc["count"]:
            problems.append(f"{name}: board ran {cases} cases, the file has {doc['count']}")
        if "servo_hash" in doc:
            servo = board["families"].get(f"{name}_servo")
            if servo is None or servo[2] != doc["servo_hash"]:
                problems.append(f"{name}_servo: board hash {servo and servo[2]} != file {doc['servo_hash']}")
    for name, (cases, mismatches, digest) in board["families"].items():
        if mismatches:
            problems.append(f"{name}: {mismatches} mismatches on the board")
        theirs = host["families"].get(name)
        if theirs is None:
            problems.append(f"{name}: the host runner did not run it")
        elif theirs[2] != digest or theirs[0] != cases:
            problems.append(f"{name}: board hash {digest} ({cases}) != host {theirs[2]} ({theirs[0]})")
    if (not board["units"] and "unit" in families) or any(board["units"]):
        problems.append(f"unit checks on the board: {board['units']}")
    for name, rc in board["rcs"].items():
        if rc != 0:
            problems.append(f"{name}: returned {rc} on the board")
    return problems


# ── the container steps ─────────────────────────────────────────────────────
SRC = "/src/native"
OUT = "/out"


def log(text):
    print(f"[fwbuild] {text}", flush=True)


def run(cmd, logname, cwd=None, timeout=None):
    path = os.path.join(OUT, "logs", logname)
    with open(path, "w", encoding="utf-8") as fh:
        proc = subprocess.run(cmd, cwd=cwd, stdout=fh, stderr=subprocess.STDOUT, text=True, timeout=timeout)
    if proc.returncode != 0:
        with open(path, encoding="utf-8", errors="replace") as fh:
            text = fh.read()
        errors = "\n".join([line for line in text.splitlines() if "error:" in line][:5])
        raise SystemExit(f"[fwbuild] {' '.join(cmd[:3])} … failed (exit {proc.returncode}): {errors}\n"
                         f"log logs/{logname}:\n{text[-4000:]}")


def authority_header(pem: bytes) -> str:
    """The provisioning authority's public point as hal_update.c compiles it (main/authority_key.h)."""
    return "#define BP_AUTHORITY_KEY " + ", ".join(f"0x{b:02x}" for b in key_raw(pem)) + "\n"


def stage(root, key_path, authority_path):
    if os.path.exists(root):
        shutil.rmtree(root)
    proj = os.path.join(root, "proj")
    skip = shutil.ignore_patterns("build", "tools", "qemu_board", "qemu_vectors", "*.sh", "*.py", "__pycache__")
    shutil.copytree(os.path.join(SRC, "firmware", "hat_a"), proj, ignore=skip)
    shutil.copytree(os.path.join(SRC, "firmware", "core"), os.path.join(proj, "components", "bp_core", "core"),
                    ignore=shutil.ignore_patterns("__pycache__"))
    os.makedirs(os.path.join(proj, "keys"))
    with open(key_path, "rb") as fh:
        raw = key_raw(fh.read())
    with open(os.path.join(proj, "keys", "verification_key.bin"), "wb") as fh:
        fh.write(raw)
    with open(os.path.join(proj, "sdkconfig.defaults.key"), "w", encoding="ascii") as fh:
        fh.write('CONFIG_SECURE_BOOT_VERIFICATION_KEY="keys/verification_key.bin"\n')
    with open(authority_path, "rb") as fh:
        header = authority_header(fh.read())
    with open(os.path.join(proj, "main", "authority_key.h"), "w", encoding="ascii") as fh:
        fh.write(header)
    return proj


def idf_build(root, variant, build_number, git_sha, logname, acceleration=None, tracker=False, fail_self_test=False, hooked=False):
    proj = os.path.join(root, "proj")
    build = os.path.join(root, "build")
    run(["idf.py", "-C", proj, "-B", build, f"-DSDKCONFIG={build}/sdkconfig",
         f"-DSDKCONFIG_DEFAULTS=sdkconfig.defaults;sdkconfig.defaults.{variant};sdkconfig.defaults.key",
         f"-DBP_BUILD_NUMBER={build_number}", f"-DBP_VARIANT_NAME={version_name(variant, acceleration, tracker, fail_self_test, hooked)}",
         f"-DBP_GIT_SHA={git_sha}", *([f"-DBP_BENCH_ACCELERATION={acceleration}"] if acceleration is not None else []),
         *(["-DBP_TRACKER=1"] if tracker else []), *(["-DBP_BENCH_FAIL_SELF_TEST=1"] if fail_self_test else []), "build"],
        logname)
    return {
        "app": os.path.join(build, f"{PROJECT}.bin"),
        "elf": os.path.join(build, f"{PROJECT}.elf"),
        "core_lib": os.path.join(build, "esp-idf", "bp_core", "libbp_core.a"),
        "bootloader": os.path.join(build, "bootloader", "bootloader.bin"),
        "partition_table": os.path.join(build, "partition_table", "partition-table.bin"),
        "ota_data": os.path.join(build, "ota_data_initial.bin"),
        "flash_args": os.path.join(build, "flash_args"),
        "map": os.path.join(build, f"{PROJECT}.map"),
        "sdkconfig": os.path.join(build, "sdkconfig"),
    }


# The calls of qemu_board/qemu_hooks.c in a staged copy of the project: (file, the text, what replaces it).
HOOKED_IDLE_US = 20_000_000
UPDATE_CUTS = 8         # power cuts in an update of the image under QEMU, unless --update-cuts says otherwise
HOOK_EDITS = (
    ("main/CMakeLists.txt", '"image_desc.c"', '"image_desc.c" "qemu_hooks.c"'),
    ("main/CMakeLists.txt", "esp_app_format esp_partition", "esp_app_format esp_partition spi_flash"),
    ("main/hal_bus.c", '#include "hal_esp32.h"\n', '#include "hal_esp32.h"\n#include "qemu_hooks.h"\n'),
    ("main/hal_bus.c", "return gpio_get_level(GPIO_NUM_0) == 0;", "return qemu_io0_low();"),
    ("main/hal_bus.c", "        bp_board_bus_tick(board);\n",
     "        qemu_bus_hook();\n        bp_board_bus_tick(board);\n"),
    ("main/hal_link.c", '#include "hal_esp32.h"\n', '#include "hal_esp32.h"\n#include "qemu_hooks.h"\n'),
    ("main/hal_link.c", "            bp_board_link_pump(board);\n",
     "            bp_board_link_pump(board);\n            qemu_link_hook(board);\n"),
    ("main/hal_link.c", "if (bp_board_link_monitor(board, &monitor)) esp_restart();",
     "if (qemu_monitor_heard(bp_board_link_monitor(board, &monitor))) esp_restart();"),
    ("main/hal_bus.c", "return rtc_time_get();", "return qemu_rtc_ticks();"),
    ("main/hal_update.c", '#include "hal_esp32.h"\n', '#include "hal_esp32.h"\n#include "qemu_hooks.h"\n'),
    ("main/hal_update.c", "    open_nvs();\n", "    qemu_slow_start();\n    open_nvs();\n"),
    # the five minutes are 20 s here
    ("components/bp_core/core/generated/bp_arm_spec.h", "#define BP_T_IDLE_TORQUE_OFF_US 300000000",
     f"#define BP_T_IDLE_TORQUE_OFF_US {HOOKED_IDLE_US}"),
    ("main/app_main.c", '#include "hal_esp32.h"\n', '#include "hal_esp32.h"\n#include "qemu_hooks.h"\n'),
    ("main/app_main.c", "    hal_esp32_start();\n", "    qemu_hooks_start();\n    hal_esp32_start();\n"),
)


def add_hooks(proj):
    for name in ("qemu_hooks.c", "qemu_hooks.h"):
        shutil.copyfile(os.path.join(SRC, "firmware", "hat_a", "qemu_board", name), os.path.join(proj, "main", name))
    for name, old, new in HOOK_EDITS:
        path = os.path.join(proj, name)
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        if text.count(old) != 1:
            raise SystemExit(f"[fwbuild] {name} no longer holds the one place for the QEMU hook: {old!r}")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text.replace(old, new))


def merged_flash(build, name):
    """The 4 MB flash QEMU starts from: the bootloader, the tables and the app at the build's own offsets."""
    path = os.path.join("/work_qemu_board", f"{name}.bin")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    run(["esptool", "--chip", "esp32", "merge-bin", "-o", path, "--pad-to-size", "4MB", "@flash_args"],
        f"qemu_board_merge_{name}.log", cwd=build)
    return path


def keep_for_the_chain(*images):
    """The flash images themselves, for ``native/tests/test_whole_chain.py``. ``hooked.bin`` is a test's: it lets go of the arm
    after 20 s, and ``flash_args``, by which an image gets onto a board, names neither."""
    folder = os.path.join(OUT, "qemu")
    os.makedirs(folder, exist_ok=True)
    for image in filter(None, images):
        shutil.copyfile(image, os.path.join(folder, os.path.basename(image)))


def qemu_path():
    return shutil.which("qemu-system-xtensa") or sorted(
        glob.glob("/opt/esp/tools/qemu-xtensa/*/qemu/bin/qemu-system-xtensa"))[-1]


def flash_images(variant, build_number, git_sha, keys, motion):
    """``(shipped, hooked)``: the image just built, and a copy of its project with the emulator's hooks; diag has none."""
    shipped = merged_flash("/work_a/build", "shipped")
    hooked = None
    if variant != "diag":
        proj = stage("/work_hooked", *keys)
        add_hooks(proj)
        idf_build("/work_hooked", variant, build_number, git_sha, "build_hooked.log", hooked=True, **motion)
        hooked = merged_flash("/work_hooked/build", "hooked")
    keep_for_the_chain(shipped, hooked)
    return shipped, hooked


def qemu_board(variant, build_number, git_sha, keys, motion, cuts, seed):
    """The whole image under QEMU (qemu_board.py, and its update qemu_update.py): ({scenario: problems}, {scenario:
    measurements}, {scenario: how often it was begun again})."""
    import qemu_board as qb  # noqa: PLC0415 - only this check needs the protocol and the simulator
    import qemu_update as qu  # noqa: PLC0415
    shipped, hooked = flash_images(variant, build_number, git_sha, keys, motion)
    elves = (f"/work_a/build/{PROJECT}.elf", None if hooked is None else f"/work_hooked/build/{PROJECT}.elf")
    found = qb.run_all(variant, qemu_path(), shipped, hooked, "/work_qemu_board", motion["tracker"], elves)
    if variant == "diag" or motion["fail_self_test"]:   # neither takes an update of its own to the end
        return found

    def read(path):
        with open(path, "rb") as fh:
            return fh.read()
    update = qu.run_all(qemu_path(), "/work_qemu_board", read(shipped), read(hooked), key_raw(read(keys[0])),
                        key_raw(read(keys[1])), cuts, seed, elves)
    return tuple({**a, **b} for a, b in zip(found, update))


def copy_outputs(art):
    names = {"app": f"{PROJECT}.bin", "elf": f"{PROJECT}.elf", "bootloader": "bootloader.bin",
             "partition_table": "partition-table.bin", "ota_data": "ota_data_initial.bin",
             "map": f"{PROJECT}.map", "sdkconfig": "sdkconfig.resolved"}
    for key, name in names.items():
        shutil.copyfile(art[key], os.path.join(OUT, name))
    # flash_args for the flat output folder: the build's offsets, the files' own names.
    lines = []
    with open(art["flash_args"], encoding="utf-8") as fh:
        for line in fh:
            parts = line.split()
            if len(parts) == 2 and parts[0].startswith("0x"):
                lines.append(f"{parts[0]} {os.path.basename(parts[1])}")
            else:
                lines.append(line.rstrip("\n"))
    with open(os.path.join(OUT, "flash_args"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")


def runner_families(source: str) -> list:
    """The families a vector runner's dispatch function knows, in its order (``strcmp(family, …)``)."""
    seen = []
    for name in re.findall(r'strcmp\(family, "(\w+)"\) == 0\) return', source):
        if name not in seen:
            seen.append(name)
    return seen


# A family's vector file is <family>.json; these read another one, or none.
FILE_OF = {"sync_read_live": "fbus.json", "collision": "detector.json", "sm_decode": None, "unit": None, "info": None}
# What one build of the kernel's runner has and the other has not (kernel_vectors.c, KV_TRACKER).
ONLY_WITH_TRACKER = {"tracker": 1, "generator": 0}


def qemu_families(native: str, tracker: int) -> list:
    """[(1 = kernel_vectors.c, family, path of its vector file or None)] of the ESP32 run built with
    BP_TRACKER = ``tracker``: everything the two host runners can run. A family without its file is an error."""
    out = []
    for kernel, runner in enumerate(("guard_vectors.c", "kernel_vectors.c")):
        with open(os.path.join(native, "firmware", "host", runner), encoding="utf-8") as fh:
            names = runner_families(fh.read())
        for name in names:
            if ONLY_WITH_TRACKER.get(name, tracker) != tracker or (tracker and not kernel):
                continue  # the guards do not know the tracker: once is enough
            file = FILE_OF.get(name, f"{name}.json")
            if file is None:
                out.append((kernel, name, None))
                continue
            found = [path for folder in ("guards", "executor", "collision")
                     for path in [os.path.join(native, "protocol", "vectors", folder, file)] if os.path.exists(path)]
            if len(found) != 1:
                raise ValueError(f"family {name}: {len(found)} files named {file}")
            out.append((kernel, name, found[0]))
    return out


def run_on_the_cpu(name, main_file, tracker, files_c, *qemu_args):
    """The qemu_vectors project built with one of its mains and run to its end: what it printed."""
    root = f"/work_qemu_{name}"
    if os.path.exists(root):
        shutil.rmtree(root)
    proj = os.path.join(root, "proj")
    shutil.copytree(os.path.join(SRC, "firmware", "hat_a", "qemu_vectors"), proj)
    main = os.path.join(proj, "main")
    shutil.copytree(os.path.join(SRC, "firmware", "core"), os.path.join(main, "core"),
                    ignore=shutil.ignore_patterns("__pycache__"))
    for source in ("guard_vectors.c", "kernel_vectors.c", "fake_bus.h"):
        shutil.copyfile(os.path.join(SRC, "firmware", "host", source), os.path.join(main, source))
    with open(os.path.join(main, "qv_files.c"), "w", encoding="ascii") as fh:
        fh.write(files_c)
    build = os.path.join(root, "build")
    run(["idf.py", "-C", proj, "-B", build, f"-DBP_TRACKER={tracker}", f"-DQV_MAIN={main_file}", "build"],
        f"qemu_build_{name}.log")
    run(["esptool", "--chip", "esp32", "merge-bin", "-o", os.path.join(root, "flash.bin"), "--fill-flash-size", "4MB",
         "@flash_args"], f"qemu_merge_{name}.log", cwd=build)
    qlog = os.path.join(OUT, "logs", f"qemu_{name}.log")
    with open(qlog, "w", encoding="utf-8") as fh:
        subprocess.run(["timeout", "900", qemu_path(), "-nographic", "-no-reboot", "-machine", "esp32", *qemu_args,
                        "-drive", f"file={os.path.join(root, 'flash.bin')},if=mtd,format=raw"],
                       stdout=fh, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
    with open(qlog, encoding="utf-8", errors="replace") as fh:
        return fh.read().replace("\r", "")


# What a cycle may cost at most, in instructions of the core: twice the dearest load of each kind on
# 2026-12-23 (cost_main.c: setpoint with the tracker 17 418, five splices 152 000). Since then the collision stop has come:
# in the bench image, which also reads the currents, a cycle that judges and trips costs 26 943 and its hold 6 082. At the ESP32's 160 MHz and
# a pessimistic three clocks an instruction, 35 000 are 0.7 ms and 300 000 are 5.6 ms of the 10 ms cycle.
CYCLE_COST_MAX = 35_000
COMMAND_COST_MAX = 300_000
COMMAND_LOADS = ("energise", "traj_eight_appends", "traj_five_splices", "moving_ring_download")


def cycle_cost(tracker: int):
    """({load: instructions of its dearest cycle}, problems) of the core on the ESP32's CPU."""
    text = run_on_the_cpu(f"cost_{tracker}", "cost_main.c", tracker, "typedef int qv_none;\n", "-icount", "shift=4")
    cost = {name: int(value) for name, value in re.findall(r"^cost (\w+) (\d+) \d+\s*$", text, re.M)}
    problems = [] if "COST end" in text and cost else ["the cost run did not reach its end"]
    for name, value in cost.items():
        limit = COMMAND_COST_MAX if name in COMMAND_LOADS else CYCLE_COST_MAX
        if value > limit:
            problems.append(f"{name}: {value} instructions, more than {limit}")
    return cost, problems


def qemu_vectors(tracker: int):
    """One run of the vector runners on the ESP32 under QEMU: (problems, the board's parsed run)."""
    core = os.path.join(SRC, "firmware", "core")
    host_dir = os.path.join(SRC, "firmware", "host")
    families = qemu_families(SRC, tracker)
    files, idents, table = {}, {}, []
    chunks = ["/* the families and their vector files, embedded by tools/fwbuild.py */\n#include <stddef.h>\n"]
    for kernel, family, path in families:
        if path is not None and path not in idents:
            with open(path, "rb") as fh:
                data = fh.read()
            idents[path] = f"qv_{len(idents)}"
            chunks.append(f"static const char {idents[path]}[] = {{{','.join(str(b) for b in data + bytes(1))}}};\n")
        if path is not None:
            with open(path, "rb") as fh:
                doc = json.load(fh)
            if doc["family"] == family:       # sync_read_live reads another family's file
                files[family] = doc
        table.append(f'    {{{kernel}, "{family}", {idents[path] if path else "NULL"}}},\n')
    chunks.append("typedef struct { int kernel; const char *family; const char *text; } qv_family_t;\n")
    chunks.append("const qv_family_t qv_families[] = {\n" + "".join(table) + "};\n")
    chunks.append("const size_t qv_families_count = sizeof qv_families / sizeof qv_families[0];\n")
    board = parse_vector_run(run_on_the_cpu(f"vectors_{tracker}", "qemu_main.c", tracker, "".join(chunks)))
    root = f"/work_qemu_vectors_{tracker}"
    # The host runners, the same sources with the image's gcc: every family's hash is held to theirs.
    host_text = []
    units = [os.path.join(core, name) for name in ("fbus.c", "guards.c", "busio.c", "executor.c", "generator.c",
                                                   "tracker.c", "watchdog.c", "gravity.c", "collision.c",
                                                   "generated/bp_msgs.c")]
    runners = []
    for name in ("guard_vectors", "kernel_vectors"):
        runners.append(os.path.join(root, name))
        run(["gcc", "-std=c11", "-O1", "-DBP_HOST_BUILD", f"-DBP_TRACKER={tracker}", "-I", core, *units,
             os.path.join(host_dir, f"{name}.c"), "-o", runners[-1], "-lm"], f"host_{name}_{tracker}.log")
    for kernel, family, path in families:
        proc = subprocess.run([runners[kernel], family, *([path] if path else [])], capture_output=True, text=True)
        host_text.append(proc.stdout)
    host = parse_vector_run("".join(host_text))
    return compare_vector_runs(board, host, files, [family for _k, family, _p in families]), board


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--variant", choices=sorted(VARIANTS), required=True)
    ap.add_argument("--build-number", type=int, required=True)
    ap.add_argument("--git-sha", required=True)
    ap.add_argument("--commit", required=True)
    ap.add_argument("--key-kind", choices=("release", "scratch", "bench"), required=True)
    ap.add_argument("--acceleration", type=int, choices=range(255), metavar="0..254")
    ap.add_argument("--tracker", action="store_true")
    ap.add_argument("--fail-self-test", action="store_true")
    ap.add_argument("--update-cuts", type=int, default=UPDATE_CUTS)
    ap.add_argument("--update-seed", type=int, default=None)
    ap.add_argument("--check-repro", action="store_true")
    ap.add_argument("--map-check", action="store_true")
    ap.add_argument("--check-key", action="store_true")
    ap.add_argument("--qemu-vectors", action="store_true")
    ap.add_argument("--qemu-board", action="store_true")
    ap.add_argument("--flash-images", action="store_true")
    args = ap.parse_args(argv)
    os.makedirs(os.path.join(OUT, "logs"), exist_ok=True)
    key_path, authority_path = keys = ("/key/verification_pub.pem", "/key/authority_pub.pem")
    with open(key_path, "rb") as fh:
        pem = fh.read()
    with open(authority_path, "rb") as fh:
        authority = fh.read()
    fingerprint = key_fingerprint(pem)
    failures = []

    import update_ground  # noqa: PLC0415 - as the QEMU tools: whoever loads this file for its parsers has no folder of tools

    log(f"build {args.variant} b{args.build_number} at /work_a")
    stage("/work_a", *keys)
    motion = {"acceleration": args.acceleration, "tracker": args.tracker, "fail_self_test": args.fail_self_test}
    name = version_name(args.variant, **motion)
    art = idf_build("/work_a", args.variant, args.build_number, args.git_sha, "build_a.log", **motion)
    manifest = {
        "schema": "edubotics-firmware-build/1",
        "board": "hat_a",
        "variant": args.variant,
        "build_number": args.build_number,
        "fw_version": f"b{args.build_number}-{name}",
        "commit": args.commit,
        "image": IMAGE,
        "app_sha256": sha256_file(art["app"]),
        "app_size": os.path.getsize(art["app"]),
        "bootloader_sha256": sha256_file(art["bootloader"]),
        "partition_table_sha256": sha256_file(art["partition_table"]),
        "repro": "not_checked",
        "map_check": "not_checked",
        "key_check": "not_checked",
        "qemu_vectors": "not_checked",
        "qemu_board": "not_checked",
        "key": fingerprint,
        "authority_key": key_fingerprint(authority),
        "key_kind": args.key_kind,
        "update_ground": update_ground.fingerprint(f"{SRC}/firmware"),
    }
    with open(art["sdkconfig"], encoding="utf-8") as fh:
        problems = resolved_config_problems(parse_sdkconfig(fh.read()), args.variant)
    with open(art["app"], "rb") as fh:
        app = fh.read()
    with open(art["bootloader"], "rb") as fh:
        bootloader = fh.read()
    problems += description_problems(image_description(app), args.variant, args.build_number, name)
    nm = subprocess.run(["xtensa-esp32-elf-nm", art["core_lib"]], capture_output=True, text=True, check=True).stdout
    problems += atomics_problems(nm)
    manifest["config_check"] = "fail" if problems else "pass"
    failures += problems
    for p in problems:
        log(f"CHECK FAILED: {p}")

    if args.check_repro:
        log("second build at /build/other/path")
        stage("/build/other/path", *keys)
        art_b = idf_build("/build/other/path", args.variant, args.build_number, args.git_sha, "build_b.log",
                          **motion)
        pairs = {k: (sha256_file(art[k]), sha256_file(art_b[k])) for k in ("app", "bootloader", "partition_table")}
        for k, (a, b) in pairs.items():
            print(f"repro {k}: {a} {b}", flush=True)
        manifest["repro"] = "identical" if all(a == b for a, b in pairs.values()) else "different"
        if manifest["repro"] != "identical":
            failures.append("the two builds differ")

    if args.map_check:
        with open(art["map"], encoding="utf-8", errors="replace") as fh:
            counts = map_radio_sections(fh.read())
        manifest["map_radio_sections"] = counts
        print(f"map: linked sections from radio libraries: {sum(counts.values())} {counts}", flush=True)
        if args.variant == "bench":
            log("map check: the bench variant carries the radio by design; not judged")
        else:
            manifest["map_check"] = "pass" if sum(counts.values()) == 0 else "fail"
            if manifest["map_check"] != "pass":
                failures.append(f"radio libraries linked: {counts}")

    if args.check_key:
        where = key_locations(pem, app, bootloader)
        gate = key_locations(authority, app, bootloader)
        manifest["key_locations"] = where
        manifest["authority_key_locations"] = gate
        print(f"key: compiled public key in app {where['app']}x, in bootloader {where['bootloader']}x; the provisioning "
              f"authority's in app {gate['app']}x", flush=True)
        # diag has no passthrough, so its linker drops the authority's key
        manifest["key_check"] = ("pass" if where["app"] >= 1 and where["bootloader"] == 0
                                 and (gate["app"] >= 1 or args.variant == "diag") else "fail")
        if manifest["key_check"] != "pass":
            failures.append(f"key locations {where}, the authority's {gate}")

    if args.qemu_vectors:
        log("every family under QEMU, without and with the tracker")
        problems, families, info, max_err = [], {}, [], {}
        for tracker in (0, 1):
            found, board = qemu_vectors(tracker)
            problems += [f"BP_TRACKER={tracker}: {p}" for p in found]
            info.append(board["info"])
            max_err.update(board["max_err"])
            suffix = " (BP_TRACKER)" if tracker else ""
            families.update({name + suffix: h for name, (_, _, h) in board["families"].items()})
            for name, (cases, mismatches, digest) in sorted(board["families"].items()):
                print(f"qemu family={name}{suffix} cases={cases} mismatches={mismatches} hash={digest}", flush=True)
        manifest["qemu_vectors"] = "fail" if problems else "pass"
        manifest["qemu_families"] = dict(sorted(families.items()))
        manifest["qemu_info"] = info[0]
        manifest["qemu_max_err"] = max_err
        print(f"qemu info: {info[0]}, max_err {max_err}", flush=True)
        failures += problems
        for p in problems:
            log(f"QEMU: {p}")

    if args.flash_images and not args.qemu_board:      # which builds them, too
        log("the flash images for native/tests/test_whole_chain.py")
        flash_images(args.variant, args.build_number, args.git_sha, keys, motion)

    if args.qemu_board:
        log("the whole image under QEMU against the simulated arm")
        problems, told, again = qemu_board(args.variant, args.build_number, args.git_sha, keys, motion, args.update_cuts,
                                          random.randrange(1 << 31) if args.update_seed is None else args.update_seed)
        manifest["qemu_board"] = "fail" if any(problems.values()) else "pass"
        manifest["qemu_board_scenarios"] = {name: "pass" if not found else found for name, found in problems.items()}
        manifest["qemu_board_told"] = {name: values for name, values in told.items() if values}
        manifest["qemu_board_begun_again"] = again
        failures += [f"qemu-board {name}: {found[0]}" for name, found in problems.items() if found]
        log("what a cycle costs the CPU")
        cost = {}
        for tracker in (0, 1):
            measured, found = cycle_cost(tracker)
            cost.update({name + (" (BP_TRACKER)" if tracker else ""): value for name, value in measured.items()})
            failures += [f"cycle cost, BP_TRACKER={tracker}: {problem}" for problem in found]
            manifest["qemu_board"] = "fail" if found else manifest["qemu_board"]
        manifest["cycle_instructions"] = cost
        for name, value in cost.items():
            print(f"cycle cost {name}: {value} instructions", flush=True)

    copy_outputs(art)
    shutil.copyfile(key_path, os.path.join(OUT, "verification_pub.pem"))
    shutil.copyfile(authority_path, os.path.join(OUT, "authority_pub.pem"))
    with open(os.path.join(OUT, "BUILD-MANIFEST.json"), "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, indent=2, sort_keys=True)
        fh.write("\n")
    print(f"app {manifest['app_sha256']}  bootloader {manifest['bootloader_sha256']}", flush=True)
    for key in ("repro", "map_check", "key_check", "qemu_vectors", "qemu_board", "config_check"):
        print(f"{key}: {manifest[key]}", flush=True)
    owner = os.environ.get("BP_HOST_UID"), os.environ.get("BP_HOST_GID")
    if all(owner):
        for dirpath, _dirs, files_ in os.walk(OUT):
            for name in files_ + [""]:
                os.chown(os.path.join(dirpath, name) if name else dirpath, int(owner[0]), int(owner[1]))
    if failures:
        print("FAILED: " + "; ".join(failures), file=sys.stderr, flush=True)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
