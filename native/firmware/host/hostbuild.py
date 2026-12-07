# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Build and run the host checks of the C codec (``bp_host``) for the tests. Stdlib only.

The build always uses the flags of B01 acceptance 2:
``cc -std=c11 -O1 -g -Wall -Wextra -Werror -fsanitize=address,undefined``; UBSan is made to stop
at its first report (``UBSAN_OPTIONS=halt_on_error=1``), so a sanitizer finding is a failed run.
``CC`` overrides the compiler. Binaries go to a temporary directory (removed at exit), never into the tree.
"""

from __future__ import annotations

import atexit
import os
import shutil
import subprocess
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
CORE = os.path.abspath(os.path.join(HERE, "..", "core"))
VECTORS = os.path.abspath(os.path.join(HERE, "..", "..", "protocol", "vectors", "codec_v0.json"))

CFLAGS = ["-std=c11", "-O1", "-g", "-Wall", "-Wextra", "-Werror", "-fsanitize=address,undefined"]
SOURCES = [
    os.path.join(CORE, "bp_frame.c"),
    os.path.join(CORE, "generated", "bp_msgs.c"),
    os.path.join(HERE, "generated", "bp_flat.c"),
    os.path.join(HERE, "bp_host.c"),
]
RUN_ENV = {"UBSAN_OPTIONS": "halt_on_error=1:print_stacktrace=1", "ASAN_OPTIONS": "abort_on_error=0"}

_BUILT: dict = {}


def compiler():
    """The C compiler to use, or None when there is none."""
    return shutil.which(os.environ.get("CC", "cc"))


def build(extra_flags=()):
    """Compile ``bp_host`` once per flag set and process; returns the binary's path."""
    key = tuple(extra_flags)
    if key in _BUILT:
        return _BUILT[key]
    cc = compiler()
    if cc is None:
        raise FileNotFoundError("no C compiler (cc) on PATH")
    outdir = tempfile.mkdtemp(prefix="bp_host_")
    atexit.register(shutil.rmtree, outdir, True)
    binary = os.path.join(outdir, "bp_host")
    cmd = [cc, *CFLAGS, *extra_flags, "-I", CORE, "-I", os.path.join(HERE, "generated"), *SOURCES, "-o", binary]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"build failed: {' '.join(cmd)}\n{result.stdout}{result.stderr}")
    _BUILT[key] = binary
    return binary


def run(binary, *args, timeout=600):
    env = dict(os.environ)
    env.update(RUN_ENV)
    return subprocess.run([binary, *args], capture_output=True, text=True, timeout=timeout, env=env)
