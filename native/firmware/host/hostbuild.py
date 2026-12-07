# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Build and run the host checks of the firmware core for the tests. Stdlib only.

``build`` makes ``bp_host`` (the protocol codec, B01); ``build_guards`` makes ``guard_vectors``
(the servo-bus codec, the register-40 rule and the boot fingerprint, B07a; the torque-on guards, B07), with
``-DBP_HOST_BUILD`` and any ``-D`` the test names (``BP_VARIANT``, ``BP_MUTANT``, …);
``build_core`` makes ``core_harness`` (the board core on a recording HAL and a fake bus, B03) for
one build variant.

Both builds always use the flags of B01 acceptance 2:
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
GUARD_SOURCES = [
    os.path.join(CORE, "fbus.c"),
    os.path.join(CORE, "guards.c"),
    os.path.join(HERE, "guard_vectors.c"),
]
CORE_SOURCES = [
    os.path.join(CORE, "bp_frame.c"),
    os.path.join(CORE, "generated", "bp_msgs.c"),
    os.path.join(CORE, "fbus.c"),
    os.path.join(CORE, "guards.c"),
    os.path.join(CORE, "busio.c"),
    os.path.join(CORE, "probe.c"),
    os.path.join(CORE, "diag.c"),
    os.path.join(CORE, "board.c"),
    os.path.join(HERE, "core_harness.c"),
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


def build_guards(extra_flags=(), defines=()):
    """Compile ``guard_vectors`` once per flag and define set and process; returns the binary's path."""
    key = ("guards", tuple(extra_flags), tuple(defines))
    if key in _BUILT:
        return _BUILT[key]
    cc = compiler()
    if cc is None:
        raise FileNotFoundError("no C compiler (cc) on PATH")
    outdir = tempfile.mkdtemp(prefix="guard_vectors_")
    atexit.register(shutil.rmtree, outdir, True)
    binary = os.path.join(outdir, "guard_vectors")
    cmd = [cc, *CFLAGS, *extra_flags, "-DBP_HOST_BUILD", *[f"-D{d}" for d in defines], "-I", CORE,
           *GUARD_SOURCES, "-o", binary]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"build failed: {' '.join(cmd)}\n{result.stdout}{result.stderr}")
    _BUILT[key] = binary
    return binary


def build_core(variant):
    """Compile ``core_harness`` for one build variant (1 prod, 2 bench, 3 diag); returns its path."""
    key = ("core", int(variant))
    if key in _BUILT:
        return _BUILT[key]
    cc = compiler()
    if cc is None:
        raise FileNotFoundError("no C compiler (cc) on PATH")
    outdir = tempfile.mkdtemp(prefix="core_harness_")
    atexit.register(shutil.rmtree, outdir, True)
    binary = os.path.join(outdir, "core_harness")
    cmd = [cc, *CFLAGS, "-DBP_HOST_BUILD", f"-DBP_VARIANT={int(variant)}", "-I", CORE, *CORE_SOURCES, "-o", binary]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"build failed: {' '.join(cmd)}\n{result.stdout}{result.stderr}")
    _BUILT[key] = binary
    return binary


def run(binary, *args, timeout=600):
    env = dict(os.environ)
    env.update(RUN_ENV)
    return subprocess.run([binary, *args], capture_output=True, text=True, timeout=timeout, env=env)
