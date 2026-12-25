# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What the power cuts of bench P7 prove something about: the update's own code and what it stands on (spec B, B10).

``fingerprint`` is one SHA-256 over the files below, without their comments and blank lines, and over the toolchain image that
fixes ESP-IDF's version, and with it its bootloader and its update functions. ``fwbuild.py`` writes it into every
BUILD-MANIFEST.json, P7 into its record, and ``pilot_gate.py`` signs no firmware whose fingerprint is another one than
the accepted records'. Everything else of the firmware may change without a new P7. Stdlib only.
"""

from __future__ import annotations

import hashlib
import os
import re

UPDATE_FILES = ("core/dfu.c", "core/dfu.h", "core/bp_hal.h", "hat_a/main/hal_update.c")
START_FILES = ("hat_a/main/app_main.c", "hat_a/main/hal_esp32.c")
SETTINGS_FILES = ("hat_a/partitions.csv", "hat_a/sdkconfig.defaults", "hat_a/sdkconfig.defaults.bench", "hat_a/sdkconfig.defaults.prod")
TOOLCHAIN_FILE = "hat_a/build.sh"
_C = re.compile(r'("(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\')|/\*.*?\*/|//[^\n]*', re.S)


def _bare(name, text):
    """What the build sees of a file."""
    text = _C.sub(lambda m: m.group(1) or " ", text) if name.endswith((".c", ".h")) else re.sub(r"(?m)^\s*#.*$", "", text)
    return "\n".join(line for line in (re.sub(r"\s+", " ", line).strip() for line in text.splitlines()) if line)


def fingerprint(firmware):
    """``firmware``: the folder ``native/firmware`` of a checkout."""
    def read(name):
        with open(os.path.join(firmware, *name.split("/")), encoding="utf-8") as fh:
            return fh.read()
    image = re.search(r'(?m)^IMAGE_REF="[^"@]+@(sha256:[0-9a-f]{64})"$', read(TOOLCHAIN_FILE))
    if image is None:
        raise ValueError(f"{TOOLCHAIN_FILE} names no toolchain image by its digest")
    whole = hashlib.sha256(image.group(1).encode())
    for name in (*UPDATE_FILES, *START_FILES, *SETTINGS_FILES):
        whole.update(b"\0" + name.encode() + b"\0" + _bare(name, read(name)).encode())
    return whole.hexdigest()
