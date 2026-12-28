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
``CC`` overrides the compiler. Binaries go to a temporary directory (removed at exit), never into the tree; the
processes of one test run share theirs (``SHARED_ENV``).

**On Windows the compiler is MinGW-w64's GCC**, for the tests alone (the app compiles nothing): the release the chip's
image is built with, by the same command line, and dependent on no Visual Studio. GitHub's image has it as ``cc.exe`` on
the machine's PATH. It has no sanitizer runtime, so there undefined behaviour ends the program at once and without a
word; addresses are checked on Linux and macOS.
"""

from __future__ import annotations

import atexit
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
CORE = os.path.abspath(os.path.join(HERE, "..", "core"))
VECTORS = os.path.abspath(os.path.join(HERE, "..", "..", "protocol", "vectors", "codec_v0.json"))

WINDOWS = sys.platform == "win32"
SANITIZERS = ["-fsanitize=undefined", "-fsanitize-trap=undefined"] if WINDOWS else ["-fsanitize=address,undefined"]
CFLAGS = ["-std=c11", "-O1", "-g", "-Wall", "-Wextra", "-Werror", *SANITIZERS]
EXE = ".exe" if WINDOWS else ""
LIBRARY = {"darwin": ".dylib", "win32": ".dll"}.get(sys.platform, ".so")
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
    os.path.join(CORE, "monitor.c"),
    os.path.join(CORE, "board.c"),
    os.path.join(HERE, "core_harness.c"),
]
# The board core with the kernel (B08): everything under core/ the prod and bench builds link.
KERNEL_CORE_SOURCES = [
    os.path.join(CORE, name) for name in (
        "bp_frame.c", "generated/bp_msgs.c", "fbus.c", "guards.c", "busio.c", "probe.c", "diag.c", "board.c",
        "executor.c", "generator.c", "tracker.c", "watchdog.c", "health.c", "monitor.c", "dfu.c", "passthrough.c",
        "gravity.c", "collision.c", "kernel.c")
]
GLUE_SOURCES = [os.path.join(HERE, "softboard_glue.c")]
# The kernel's integer families (stop, generator, setpoint_validate, tracker, read_fail) and the collision stop's
# float families (gravity, collision; B16).
KERNEL_VECTOR_SOURCES = [
    os.path.join(CORE, name) for name in (
        "generated/bp_msgs.c", "fbus.c", "busio.c", "executor.c", "generator.c", "tracker.c", "watchdog.c",
        "gravity.c", "collision.c")
] + [os.path.join(HERE, "kernel_vectors.c")]
# The plain build of the shared library the soft board loads with ctypes (an ASan library cannot be
# loaded into a Python without the sanitizer runtime): spec B, B08 "plain -O1 -g".
LIB_CFLAGS = ["-std=c11", "-O1", "-g", "-Wall", "-Wextra", "-Werror", "-fPIC", "-shared"]
RUN_ENV = {"UBSAN_OPTIONS": "halt_on_error=1:print_stacktrace=1", "ASAN_OPTIONS": "abort_on_error=0"}
# The libraries a build with the kernel links: the gravity model's sinf/cosf (B16) are libm's, which glibc keeps
# apart from libc (macOS links it with libSystem).
LDLIBS = ["-lm"]

_BUILT: dict = {}
# A folder in which the processes of one run share their builds (.github/scripts/unit_test_partition.py sets it).
SHARED_ENV = "EDUBOTICS_HOST_BUILDS"


def compiler():
    """The C compiler to use, or None when there is none."""
    return shutil.which(os.environ.get("CC", "cc"))


def need_compiler(test, what="the firmware core"):
    """For a ``unittest.TestCase`` that needs the C compiler: return when there is one. Without one the
    test is skipped with its reason on a workstation and FAILS under GitHub Actions, so a runner that lost
    its compiler never turns the C side's checks into silent skips (review CI-20); and on the native proof's
    legs, whose tests on Windows run as a user who sees no GITHUB_ACTIONS. Every native test that
    needs the compiler asks this, and nothing else decides it (``test_native_compiler_required.py``)."""
    if compiler() is not None:
        return
    reason = f"no C compiler ({os.environ.get('CC', 'cc')}) on PATH: {what} is not checked here"
    if os.environ.get("GITHUB_ACTIONS") or os.environ.get("EDUBOTICS_NATIVE_STACK") == "1":
        test.fail(reason)
    test.skipTest(reason)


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
    binary = os.path.join(outdir, "bp_host" + EXE)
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
    binary = os.path.join(outdir, "guard_vectors" + EXE)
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
    binary = os.path.join(outdir, "core_harness" + EXE)
    cmd = [cc, *CFLAGS, "-DBP_HOST_BUILD", f"-DBP_VARIANT={int(variant)}", "-I", CORE, *CORE_SOURCES, "-o", binary]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"build failed: {' '.join(cmd)}\n{result.stdout}{result.stderr}")
    _BUILT[key] = binary
    return binary


def _compile(key, prefix, out_name, cmd_tail, core=CORE):
    if key in _BUILT:
        return _BUILT[key]
    cc = compiler()
    if cc is None:
        raise FileNotFoundError("no C compiler (cc) on PATH")
    cmd = [cc, *cmd_tail, "-o"]
    # A run of many processes shares the builds of the core as it is; a ``core_with`` copy is its process's own.
    shared = os.environ.get(SHARED_ENV) if core == CORE else None
    kept = os.path.join(shared, hashlib.sha256(repr(cmd).encode()).hexdigest()[:16] + "_" + out_name) if shared else None
    if kept and os.path.exists(kept):
        _BUILT[key] = kept
        return kept
    outdir = tempfile.mkdtemp(prefix=prefix)
    atexit.register(shutil.rmtree, outdir, True)
    binary = os.path.join(outdir, out_name)
    cmd += [binary, *LDLIBS]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"build failed: {' '.join(cmd)}\n{result.stdout}{result.stderr}")
    if kept:
        whole = kept + f".{os.getpid()}"
        shutil.move(binary, whole)                       # whole before anybody sees it
        try:
            os.replace(whole, kept)
        except PermissionError:                          # Windows: somebody was faster and has the same one loaded
            if not os.path.exists(kept):
                raise
            os.unlink(whole)
        binary = kept
    _BUILT[key] = binary
    return binary


def _kernel_defines(variant, tracker, defines):
    return ["-DBP_HOST_BUILD", f"-DBP_VARIANT={int(variant)}", f"-DBP_TRACKER={1 if tracker else 0}",
            *[f"-D{d}" for d in defines]]


def core_with(edits):
    """A copy of ``core/`` with planted faults: ``edits`` [(file, text that is there once, its replacement)]."""
    root = tempfile.mkdtemp(prefix="bp_core_")
    atexit.register(shutil.rmtree, root, True)
    core = os.path.join(root, "core")
    shutil.copytree(CORE, core)
    for name, old, new in edits:
        path = os.path.join(core, name)
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        if text.count(old) != 1:
            raise ValueError(f"{name} holds the text of this fault {text.count(old)} times: {old!r}")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text.replace(old, new))
    return core


def _core_sources(core):
    return [os.path.join(core, os.path.relpath(path, CORE)) for path in KERNEL_CORE_SOURCES]


def build_kernel_lib(variant=1, tracker=False, defines=(), core=CORE):
    """``libbpkernel`` (the board core with the kernel and the soft board's flat entry points) for one
    variant, with or without the tracker: a plain ``-O1 -g`` shared library for ctypes. ``core`` may be a
    ``core_with`` copy."""
    key = ("kernel_lib", int(variant), bool(tracker), tuple(defines), core)
    return _compile(key, "bpkernel_", "libbpkernel" + LIBRARY,
                    [*LIB_CFLAGS, *_kernel_defines(variant, tracker, defines), "-I", core, "-I", HERE,
                     *_core_sources(core), *GLUE_SOURCES], core)


def copy_of(library):
    """The same library once more: loaded from a path of its own it has ``static`` memory of its own."""
    outdir = tempfile.mkdtemp(prefix="bpkernel_copy_")
    atexit.register(shutil.rmtree, outdir, True)
    return shutil.copy(library, outdir)


def build_replay(variant=1, tracker=False, extra_flags=()):
    """The sanitised trace replay runner (``trace_replay.c``) for one variant (B08 acceptance 9)."""
    key = ("replay", int(variant), bool(tracker), tuple(extra_flags))
    return _compile(key, "trace_replay_", "trace_replay" + EXE,
                    [*CFLAGS, *extra_flags, *_kernel_defines(variant, tracker, ()), "-I", CORE, "-I", HERE,
                     *KERNEL_CORE_SOURCES, *GLUE_SOURCES, os.path.join(HERE, "trace_replay.c")])


def build_two_tasks(sanitize="thread", core=CORE, defines=()):
    """``two_tasks``: the core with its kernel on two real threads (``two_tasks.c``), under ThreadSanitizer. ``core``
    may be a ``core_with`` copy."""
    flags = [flag for flag in CFLAGS if not flag.startswith("-fsanitize")] + ["-O2", f"-fsanitize={sanitize}", "-pthread"]
    return _compile(("two_tasks", sanitize, core, tuple(defines)), "two_tasks_", "two_tasks" + EXE,
                    [*flags, *_kernel_defines(1, False, defines), "-I", core, "-I", HERE, *_core_sources(core),
                     os.path.join(HERE, "two_tasks.c")], core)


def build_idle_walk(core=CORE, defines=()):
    """``idle_walk``: the idle torque-off across restarts, at random (``idle_walk.c``). ``core`` may be a ``core_with``
    copy."""
    return _compile(("idle_walk", core, tuple(defines)), "idle_walk_", "idle_walk" + EXE,
                    ["-std=c11", "-O2", "-Wall", "-Wextra", "-Werror", *_kernel_defines(1, False, defines), "-I", core,
                     "-I", HERE, *_core_sources(core), os.path.join(HERE, "idle_walk.c")], core)


def build_fuzz_passthrough(allowed, core=CORE):
    """``fuzz_passthrough``: random packets to the servos and random replies, sanitised (``fuzz/fuzz_passthrough.c``).
    ``allowed``: the registers a WRITE may touch, for its own judge. ``core`` may be a ``core_with`` copy."""
    registers = ",".join(str(r) for r in sorted(allowed))
    return _compile(("fuzz_passthrough", registers, core), "fuzz_passthrough_", "fuzz_passthrough",
                    [*CFLAGS, *_kernel_defines(1, False, ()), f"-DALLOWED={{{registers}}}", "-I", core, "-I", HERE,
                     *_core_sources(core), os.path.join(HERE, "fuzz", "fuzz_passthrough.c")], core)


def build_kernel_vectors(tracker=False, extra_flags=(), defines=()):
    """The sanitised runner of the kernel's integer families (``kernel_vectors.c``)."""
    key = ("kernel_vectors", bool(tracker), tuple(extra_flags), tuple(defines))
    return _compile(key, "kernel_vectors_", "kernel_vectors" + EXE,
                    [*CFLAGS, *extra_flags, *_kernel_defines(1, tracker, defines), "-I", CORE,
                     *KERNEL_VECTOR_SOURCES])


def run(binary, *args, timeout=600):
    env = dict(os.environ)
    env.update(RUN_ENV)
    return subprocess.run([binary, *args], capture_output=True, text=True, timeout=timeout, env=env)
