# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The native Python stack: its locks, its one interpreter base and what is installed (spec C, C4-01).

``depsfree`` tests read files only (they also run on python-tests' Python 3.12, through
``robotis_ai_setup/tests/test_depsfree_native_suite.py``); the shape of every lock and of every
hash-checked install site is ``robotis_ai_setup/tests/test_python_hash_locks.py``'s:

* the engine locks pin the stack acceptance (1) names; no lock holds an excluded package or
  torchcodec, and nothing but PyTorch's ``+cpu`` label differs between the two platforms;
* every exclusion is named in ``requirements-engine.in`` with its reason, and that is the list the
  script hands to ``uv pip compile --excludes``;
* a test lock shares every package it has in common with its engine lock, at one version;
* the capture lock is the WSL GUI's OpenCV and numpy;
* ``python.pin`` names exactly one base (acceptance 8);
* ``platform_skips.json`` is well formed, and the server suite's conftest applies it as its
  docstring says (scratch projects, serially and under pytest-xdist);
* with ``EDUBOTICS_PROOF_DIAGNOSTICS`` that conftest writes every failure while the run goes and
  dumps the stacks of a process that does not end after its tests (the same scratch projects).

``stack`` tests need the stack itself (both legs of the proof workflow; a workstation's
``make_dev_venv.sh`` venv): the recorder closure imports in a child interpreter and loads none of
the excluded packages; the interpreter holds exactly its platform's locks; every requirement the
installed packages declare is met except exactly the named exclusions. ``windows`` / ``linux``
tests check each leg's interpreter against ``python.pin``.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "native" / "protocol"))
import reference_paths  # noqa: E402  (spec B §8.8: the one place naming today's product paths)

SERVER_ROOT = Path(reference_paths.abspath(reference_paths.SERVER_PACKAGE_PARENT))
PACKAGING = REPO / "native" / "packaging"
sys.path.insert(0, str(PACKAGING))
import import_roots  # noqa: E402
ENGINE_IN = PACKAGING / "requirements-engine.in"
CAPTURE_IN = PACKAGING / "requirements-capture.in"
TEST_IN = PACKAGING / "requirements-test.in"
PYTHON_PIN = PACKAGING / "python.pin"
LOCK_SCRIPT = REPO / ".github" / "scripts" / "python_locks.sh"
STAGE_BASE = PACKAGING / "stage_base.ps1"
GUI_LOCK = REPO / "robotis_ai_setup" / "gui" / "requirements.lock"
MAKE_DEV_VENV = PACKAGING / "make_dev_venv.sh"

# platform -> (engine lock, test lock). darwin is a workstation's make_dev_venv.sh venv, which
# installs the Linux locks' versions (their local labels dropped: macOS torch has no `+cpu`).
LOCKS = {
    "win32": (PACKAGING / "requirements-engine.win.lock", PACKAGING / "requirements-test.win.lock"),
    "linux": (PACKAGING / "requirements-engine.linux.lock", PACKAGING / "requirements-test.linux.lock"),
}
LOCKS["darwin"] = LOCKS["linux"]
CAPTURE_LOCK = PACKAGING / "requirements-capture.win.lock"

# What no lock may hold: C4-01's acceptance (1), plus torchcodec (Rule §5).
EXCLUDED = {"rerun-sdk", "wandb", "cmake", "imageio-ffmpeg", "pynput", "evdev", "python-xlib", "torchcodec"}
# The part of it LeRobot 0.6.1 with its `dataset` extra still asks for: requirements-engine.in's `#! exclude` lines.
ASKED_FOR = {"cmake", "torchcodec"}
# The import names of the excluded distributions: what must never be in sys.modules.
EXCLUDED_MODULES = {"rerun", "wandb", "cmake", "imageio_ffmpeg", "pynput", "evdev", "Xlib", "torchcodec"}
# The recorder's, Daten's and the cloud client's import closure on the stack (spec B's S7 probe,
# CLOSURE_061, plus the server modules of those three paths that import without ROS). "module:name"
# also requires the name. psutil and serial are here because no requirement declares them: LeRobot
# 0.5.1 brought them in by itself.
CLOSURE = (
    "numpy", "torch", "torchvision", "av", "pyarrow", "pyarrow.parquet", "pyarrow.compute", "pandas", "cv2",
    "pupil_apriltags", "psutil", "serial", "serial.tools.list_ports", "tqdm", "deepdiff", "httpx",
    "huggingface_hub", "aiohttp", "cryptography.hazmat.primitives.ciphers.aead",
    "cryptography.hazmat.primitives.asymmetric.ec", "cryptography.hazmat.primitives.kdf.hkdf",
    "lerobot.configs:RGBEncoderConfig", "lerobot.configs:encoder_config_from_video_info",
    "lerobot.utils.constants:DEFAULT_FEATURES",
    "lerobot.common.control_utils:sanity_check_dataset_robot_compatibility",
    "lerobot.datasets.utils:create_lerobot_dataset_card",
    "lerobot.datasets.dataset_metadata:LeRobotDatasetMetadata",
    "lerobot.datasets.video_utils:decode_video_frames", "lerobot.datasets.compute_stats:aggregate_stats",
    "lerobot.datasets.lerobot_dataset:LeRobotDataset",
    "physical_ai_server.data_processing.lerobot_dataset_wrapper",
    "physical_ai_server.data_processing.dataset_sync", "physical_ai_server.data_processing.v3_surgery",
    "physical_ai_server.data_processing.hf_token_crypto", "physical_ai_server.inference.chunk_engine",
    "physical_ai_server.inference.cloud_client", "truststore",
)

_ENTRY = re.compile(r"^([A-Za-z0-9][A-Za-z0-9_.-]*)==([0-9][0-9A-Za-z.+!-]*) \\$")
_HASH = re.compile(r"^    --hash=sha256:[0-9a-f]{64}( \\)?$")
_EXCLUDE = re.compile(r"^#! exclude ([A-Za-z0-9][A-Za-z0-9._-]*):(.*)$")


def norm(name: str) -> str:
    """PEP 503."""
    return re.sub(r"[-_.]+", "-", name).lower()


def lock_entries(path: Path) -> dict[str, tuple[str, list[str]]]:
    """name -> (version, hashes) of a uv-written lock; fails on any other line shape."""
    entries: dict[str, tuple[str, list[str]]] = {}
    current = None
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            current = None
            continue
        entry = _ENTRY.match(line)
        if entry:
            current = norm(entry[1])
            assert current not in entries, f"{path.name}:{number}: {current} twice"
            entries[current] = (entry[2], [])
            continue
        if _HASH.match(line) and current is not None:
            entries[current][1].append(line.split("sha256:", 1)[1].rstrip(" \\"))
            continue
        raise AssertionError(f"{path.name}:{number}: not a hashed `name==version` entry: {line!r}")
    return entries


def versions(path: Path) -> dict[str, str]:
    return {name: version for name, (version, _hashes) in lock_entries(path).items()}


def exclusions() -> dict[str, str]:
    """name -> reason of every `#! exclude <name>: <reason>` line of requirements-engine.in."""
    found = {}
    for line in ENGINE_IN.read_text(encoding="utf-8").splitlines():
        match = _EXCLUDE.match(line)
        if match:
            found[norm(match[1])] = match[2].strip()
    return found


_REQUIREMENT = re.compile(r"([A-Za-z0-9][A-Za-z0-9_.-]*)(?:\[([a-z,]+)\])?(?:==([0-9][0-9A-Za-z.+!-]*))?")


def requirement_lines(path: Path) -> dict[str, str | None]:
    """name -> exact version (None when unpinned) of every requirement line of an input."""
    out = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        match = _REQUIREMENT.fullmatch(line)
        assert match, f"{path.name}: only `name[extras]` or `name[extras]==version` lines, not {line!r}"
        out[norm(match[1])] = match[3]
    return out


def asked_extras(path: Path) -> list[tuple[str, str]]:
    """(name, extra) of every extra an input asks for."""
    lines = (line.split("#", 1)[0].strip() for line in path.read_text(encoding="utf-8").splitlines())
    found = [_REQUIREMENT.fullmatch(line) for line in lines if line]
    return [(norm(m[1]), extra) for m in found if m and m[2] for extra in m[2].split(",")]


def release(version: str) -> tuple[int, ...]:
    """The numeric release of a version, without its local label (2.7.0+cpu -> (2, 7, 0))."""
    return tuple(int(part) for part in re.match(r"^\d+(?:\.\d+)*", version)[0].split("."))


def read_pin() -> dict:
    return json.loads(PYTHON_PIN.read_text(encoding="utf-8"))


def child(code: str, timeout: int = 600) -> subprocess.CompletedProcess:
    """Run `code` in a fresh, isolated interpreter of this one, with the server package importable."""
    prelude = f"import sys; sys.path.insert(0, {str(SERVER_ROOT)!r})\n"
    return subprocess.run([sys.executable, "-I", "-c", prelude + textwrap.dedent(code)],
                          capture_output=True, text=True, timeout=timeout)


# ---------------------------------------------------------------------------------------------
# depsfree: the files


@pytest.mark.depsfree
def test_the_engine_locks_pin_the_stack():
    """Acceptance (1), the text half: the same LeRobot, numpy, torch and detector on both platforms."""
    win, linux = versions(LOCKS["win32"][0]), versions(LOCKS["linux"][0])
    for plat, pins in (("win32", win), ("linux", linux)):
        assert pins["lerobot"] == "0.6.1", plat
        assert (2, 0) <= release(pins["numpy"])[:2] < (2, 3), (plat, pins["numpy"])
        assert pins["pupil-apriltags"] == "1.0.4.post11", plat
        assert release(pins["opencv-python-headless"]) < (4, 14), plat
        assert "opencv-python" not in pins and "opencv-contrib-python-headless" not in pins, plat
        assert not set(pins) & EXCLUDED, (plat, sorted(set(pins) & EXCLUDED))
        assert not [n for n in pins if n.startswith("nvidia-") or n in ("triton", "pytorch-triton")], plat
    # PyPI's Windows wheel of torch 2.7.0 is the CPU build; on Linux the CPU build is PyTorch's +cpu.
    assert (win["torch"], win["torchvision"]) == ("2.7.0", "0.22.0")
    assert (linux["torch"], linux["torchvision"]) == ("2.7.0+cpu", "0.22.0+cpu")
    # Everything but PyTorch's local label is one version on both platforms.
    shared = set(win) & set(linux)
    assert {n: (win[n], linux[n]) for n in shared
            if win[n].split("+")[0] != linux[n].split("+")[0]} == {}
    assert set(win) ^ set(linux) <= {"colorama"}, sorted(set(win) ^ set(linux))


@pytest.mark.depsfree
def test_every_input_pin_is_in_its_locks():
    for source, locks in ((ENGINE_IN, (LOCKS["win32"][0], LOCKS["linux"][0])),
                          (CAPTURE_IN, (CAPTURE_LOCK,)),
                          (TEST_IN, (LOCKS["win32"][1], LOCKS["linux"][1]))):
        for lock in locks:
            pins = versions(lock)
            for name, version in requirement_lines(source).items():
                assert name in pins, (lock.name, name)
                if version is not None:
                    assert pins[name].split("+")[0] == version, (lock.name, name, pins[name], version)


@pytest.mark.depsfree
def test_every_exclusion_is_named_with_its_reason_and_reaches_the_resolver():
    named = exclusions()
    assert set(named) == ASKED_FOR
    for name, reason in named.items():
        assert len(reason.split()) >= 4, f"{name}: say why it is excluded"
    script = LOCK_SCRIPT.read_text(encoding="utf-8")
    # The exact line that turns `#! exclude <name>:` into the --excludes file, and both engine locks
    # pass it; nothing else may decide what is left out.
    assert ("sed -n 's/^#! exclude \\([A-Za-z0-9][A-Za-z0-9._-]*\\):.*$/\\1/p' "
            "native/packaging/requirements-engine.in > \"$excludes\"") in script
    engine_calls = re.findall(r"lock native/packaging/requirements-engine\.(win|linux)\.lock [^\n]*\\\n\s*\"([^\"]*)\"",
                              script)
    assert sorted(p for p, _flags in engine_calls) == ["linux", "win"]
    for platform, flags in engine_calls:
        assert "--only-binary :all:" in flags and "--excludes $excludes" in flags, platform
        assert ("--torch-backend cpu" in flags) == (platform == "linux"), platform
    assert "--no-emit-package" not in script.split("# The native app", 1)[1]


@pytest.mark.depsfree
def test_a_test_lock_shares_its_engine_locks_versions():
    for plat in ("win32", "linux"):
        engine, test = (lock_entries(p) for p in LOCKS[plat])
        for name in set(engine) & set(test):
            assert engine[name][0] == test[name][0], (plat, name)
            assert sorted(engine[name][1]) == sorted(test[name][1]), (plat, name, "the same files")
        assert {"pytest", "pytest-xdist", "execnet", "pyyaml", "pefile"} <= set(test), plat


@pytest.mark.depsfree
def test_the_capture_lock_is_the_wsl_guis_opencv_and_numpy():
    """Acceptance (2): the capture site's OpenCV and numpy equal the WSL GUI lock's while it exists."""
    assert GUI_LOCK.is_file(), "the WSL GUI lock is gone (C7-06): replace this lockstep, do not delete it"
    gui = versions(GUI_LOCK)
    wanted = {"opencv-python": gui["opencv-python"], "numpy": gui["numpy"]}
    assert requirement_lines(CAPTURE_IN) == wanted
    capture = versions(CAPTURE_LOCK)
    assert {n: capture[n] for n in wanted} == wanted
    assert "opencv-python-headless" not in capture, "each site directory holds exactly one cv2"


@pytest.mark.depsfree
def test_python_pin_names_one_current_base():
    """Acceptance (8): one python-build-standalone base, >= 3.13.18, with its sha256 and policy."""
    pin = read_pin()
    assert set(pin) == {"schema", "implementation", "version", "release", "file", "url", "sha256",
                        "archive_root", "verify", "patch_policy", "checked"}
    assert pin["schema"] == "edubotics-python-pin/1"
    assert pin["implementation"] == "python-build-standalone"
    version = tuple(int(p) for p in pin["version"].split("."))
    assert version[:2] == (3, 13) and version >= (3, 13, 18), pin["version"]
    assert re.fullmatch(r"\d{8}", pin["release"])
    expected_file = f"cpython-{pin['version']}+{pin['release']}-x86_64-pc-windows-msvc-install_only_stripped.tar.gz"
    assert pin["file"] == expected_file
    assert pin["url"] == ("https://github.com/astral-sh/python-build-standalone/releases/download/"
                          f"{pin['release']}/{expected_file.replace('+', '%2B')}")
    assert pin["url"].endswith("-x86_64-pc-windows-msvc-install_only_stripped.tar.gz")
    assert re.fullmatch(r"[0-9a-f]{64}", pin["sha256"])
    assert pin["archive_root"] == "python"
    assert "sha256" in pin["verify"] and "build" in pin["verify"]
    text = PYTHON_PIN.read_text(encoding="utf-8")
    assert "python.org" not in text and "embed" not in text.lower()
    assert "stage" not in json.dumps(sorted(pin)), "no stage and no active_stage key"


# Every library python-build-standalone bundles into the 3.13 Windows archive (its
# cpython-windows/build.py: the extension -> download table, tk-windows-bin-8615 and mpdecimal for
# 3.13; expat is CPython's own vendored copy), and pip as the archive ships it.
BUNDLED = {"cpython", "openssl", "zlib", "xz", "bzip2", "libffi", "sqlite", "mpdecimal", "tcl-tk", "pip"}
REACH = {"network", "downloaded data", "local", "build", "unused"}


@pytest.mark.depsfree
def test_the_pin_moves_for_every_security_fix_it_carries():
    """Owner, 2026-12-12: the pin moves, through the proof run, for a CPython 3.13 security release AND for
    a python-build-standalone rebuild whose bundled library carries a security fix; every bundled library
    is named and rated by how the app reaches it."""
    policy = read_pin()["patch_policy"]
    assert set(policy) == {"rule", "moves_for", "not_bundled"}
    for word in ("security release", "security fix", "proof run", "next app release", "K21", "owner question"):
        assert word in policy["rule"], word
    rows = {row["what"]: row for row in policy["moves_for"]}
    assert set(rows) == BUNDLED
    for name, row in rows.items():
        assert set(row) == {"what", "in_archive", "reach", "why"}, name
        assert row["reach"] in REACH, name
        assert row["in_archive"] and len(row["why"].split()) >= 8, name
    # What the app reaches over a network decides an out-of-cycle question first.
    assert {n for n, r in rows.items() if r["reach"] == "network"} == {"cpython", "openssl", "zlib"}
    # The zlib the network reaches is CPython's built-in module, linked into python313.dll (build.py's
    # "zlib" download for 3.13); DLLs\zlib1.dll is the Tcl/Tk bundle's own copy, imported by tcl86t.dll only.
    assert "python313.dll" in rows["zlib"]["in_archive"] and "zlib1.dll" not in rows["zlib"]["in_archive"]
    assert "zlib1.dll" in rows["tcl-tk"]["in_archive"]
    for absent in ("setuptools", "zstd", "libuuid"):
        assert absent in policy["not_bundled"]


@pytest.mark.depsfree
def test_the_pin_is_the_newest_release_with_a_security_fix():
    """Re-judged 2026-12-12: 20261208 moved libffi 3.8.2 -> 3.8.3 and xz 5.8.4 -> 5.8.5, both with
    security fixes (GHSA), so the pin moved; 20261211 is that build plus pip 26.3.1 and a macOS-only change."""
    pin = read_pin()
    assert int(pin["release"]) >= 20261208
    for fact in ("libffi 3.8.3", "xz 5.8.5", "SQLite 3.55.0", "pip 26.3.1", "OpenSSL 3.5.10", "SHA256SUMS",
                 "gh attestation verify", "1000-byte prefix", "zlib 1.4 (built into python313.dll)",
                 "zlib1.dll 1.3.1 belongs to Tcl/Tk", "bzip2 1.0.8"):
        assert fact in pin["checked"], fact


def _powershell():
    """Windows PowerShell 5.1 on Windows (what the stage runs under), pwsh elsewhere; $EDUBOTICS_PWSH first."""
    explicit = os.environ.get("EDUBOTICS_PWSH")
    if explicit:
        return explicit
    found = (shutil.which("powershell") if sys.platform == "win32" else None) or shutil.which("pwsh")
    if found is None:
        if os.environ.get("GITHUB_ACTIONS") == "true":
            pytest.fail("no PowerShell on this GitHub runner: the stage's refusals cannot be run")
        pytest.skip("no PowerShell here (install pwsh, or set EDUBOTICS_PWSH)")
    return found


def _stage(script: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run([_powershell(), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File",
                           str(script), *args], capture_output=True, text=True, timeout=180)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.mark.depsfree
def test_the_stage_refuses_an_archive_whose_sha256_is_not_the_pins(tmp_path):
    """stage_base.ps1, RUN: an archive that is not python.pin's is refused before anything is unpacked."""
    archive = tmp_path / "bogus.tar.gz"
    archive.write_bytes(b"not the interpreter")
    destination = tmp_path / "stage"
    result = _stage(STAGE_BASE, "-Destination", str(destination), "-Archive", str(archive))
    out = result.stdout + result.stderr
    assert result.returncode == 1, out
    assert (f"[stage_base] refused: the interpreter archive hashes to {_sha256(archive)}, "
            f"python.pin says {read_pin()['sha256']}") in out, out
    assert list(destination.iterdir()) == [], "nothing was unpacked"


def _pin_variants():
    pin = read_pin()
    base = "https://github.com/astral-sh/python-build-standalone/releases/download/"
    other = pin["file"].replace(pin["release"], "20261124")
    return {
        "a python.org embeddable": (
            {"url": "https://www.python.org/ftp/python/3.13.17/python-3.13.17-embed-amd64.zip"}, "the url is not"),
        "another host under the project's prefix text": (
            {"url": "https://github.com.evil.example/astral-sh/python-build-standalone/releases/download/"
                    + pin["release"] + "/" + pin["file"]}, "the url is not"),
        "another release's asset": ({"url": base + "20261124/" + other.replace("+", "%2B")}, "the url is not"),
        "a file that leaves the download directory": ({"file": "..\\..\\" + pin["file"]}, "file is not"),
        "a sha256 that is no digest": ({"sha256": "0" * 63}, "sha256 is not"),
        "another CPython minor": ({"version": "3.14.2"}, "version, release or archive_root"),
        "another schema": ({"schema": "edubotics-python-pin/2"}, "unknown schema"),
    }


@pytest.mark.depsfree
@pytest.mark.parametrize("case", sorted(_pin_variants()))
def test_the_stage_refuses_a_pin_that_is_not_a_python_build_standalone_asset(tmp_path, case):
    """stage_base.ps1, RUN with a python.pin it must refuse — even when the archive matches the pin's sha256,
    so only the pin check can stop it."""
    change, reason = _pin_variants()[case]
    packaging = tmp_path / "packaging"
    packaging.mkdir()
    shutil.copy(STAGE_BASE, packaging / STAGE_BASE.name)
    archive = tmp_path / "archive.tar.gz"
    archive.write_bytes(b"an archive whose sha256 the pin names")
    pin = {**read_pin(), "sha256": _sha256(archive), **change}
    (packaging / "python.pin").write_text(json.dumps(pin, indent=2), encoding="utf-8")
    result = _stage(packaging / STAGE_BASE.name, "-Destination", str(tmp_path / "stage"), "-Archive", str(archive))
    out = result.stdout + result.stderr
    assert result.returncode == 1, out
    assert f"[stage_base] refused: python.pin: {reason}" in out, out


@pytest.mark.depsfree
def test_the_stage_keeps_both_refusals_in_their_place():
    """The two lines the run tests above exercise, as they are written (a mutation of either fails here too)."""
    stage = STAGE_BASE.read_text(encoding="utf-8-sig")
    assert ("    if ($hash -cne $pin.sha256) { throw \"the interpreter archive hashes to $hash, python.pin says "
            "$($pin.sha256)\" }") in stage
    assert ("    if ($pin.url -cne $expectedUrl) { throw 'python.pin: the url is not the python-build-standalone "
            "release asset of its release and file' }") in stage
    # The hash is checked before tar.exe ever sees the archive.
    assert stage.index("if ($hash -cne $pin.sha256)") < stage.index("& tar.exe -xzf $Archive")


@pytest.mark.depsfree
def test_the_stage_writes_its_path_file_and_proves_the_interpreter_reads_it():
    """The product's _pth: the standard library first, then the engine site, then the import roots
    (test_import_roots.py); and the probe holds the staged interpreter to exactly that, isolated (the Windows
    leg's own test runs it; this keeps the lines)."""
    stage = STAGE_BASE.read_text(encoding="utf-8-sig")
    assert "$ProductPth = @('Lib', 'DLLs', '..\\site')" in stage
    assert ("$expected = @('1') + ($ProductPth | ForEach-Object { [IO.Path]::GetFullPath((Join-Path $baseDir $_)) })"
            " + ($rootLines | ForEach-Object { [IO.Path]::GetFullPath($_) })" in stage)
    assert "print(sys.flags.isolated)" in stage


@pytest.mark.depsfree
def test_the_dev_venv_takes_the_linux_locks_versions_without_deps():
    """make_dev_venv.sh (development only; tests/test_python_hash_locks.py fences the stage's and the
    proof's hash-checked installs): the Linux locks' versions, python.pin's CPython, --no-deps."""
    dev = MAKE_DEV_VENV.read_text(encoding="utf-8")
    assert "native/packaging/requirements-engine.linux.lock native/packaging/requirements-test.linux.lock" in dev
    assert '--no-deps --only-binary :all: -r "$pins"' in dev
    assert "native/packaging/python.pin" in dev and '--python "$version"' in dev


# ---------------------------------------------------------------------------------------------
# stack: the interpreter with the locks installed


def _this_platform_locks() -> tuple[Path, Path]:
    assert sys.platform in LOCKS, f"no native lock for {sys.platform}"
    return LOCKS[sys.platform]


@pytest.mark.stack
def test_every_entry_is_hashed_and_the_recorder_closure_imports():
    engine, test = _this_platform_locks()
    for path in (engine, test):
        for name, (_version, hashes) in lock_entries(path).items():
            assert hashes, f"{path.name}: {name} has no hash"
    result = child("""
        import av, aiohttp, cryptography, cv2, pupil_apriltags, pyarrow, torch
        import lerobot.datasets.lerobot_dataset
        codec = av.codec.Codec('libx264', 'w')
        print('codec', codec.name)
    """)
    assert result.returncode == 0, result.stderr[-4000:]
    assert "codec libx264" in result.stdout


@pytest.mark.stack
def test_the_recorder_closure_never_imports_an_excluded_package():
    """Acceptance (1): the closure imports in a child interpreter and none of the excluded is loaded."""
    result = child(f"""
        import importlib, json
        failed = {{}}
        for name in {CLOSURE!r}:
            module, _, attribute = name.partition(':')
            try:
                found = importlib.import_module(module)
                if attribute:
                    getattr(found, attribute)
            except Exception as exc:
                failed[name] = repr(exc)
        loaded = sorted(m for m in sys.modules if m.split('.')[0] in {sorted(EXCLUDED_MODULES)!r})
        print(json.dumps({{'failed': failed, 'loaded': loaded}}))
    """)
    assert result.returncode == 0, result.stderr[-4000:]
    report = json.loads(result.stdout.strip().splitlines()[-1])
    assert report == {"failed": {}, "loaded": []}


@pytest.mark.stack
def test_the_interpreter_holds_exactly_its_locks():
    """Nothing beside the two locks (a venv's own pip aside): the proof ran on the product's set."""
    from importlib import metadata

    wanted = {}
    for path in _this_platform_locks():
        wanted.update(versions(path))
    installed = {}
    for dist in metadata.distributions():
        name = norm(dist.metadata["Name"])
        if name in installed and installed[name] != dist.version:
            raise AssertionError(f"{name} twice on sys.path: {installed[name]} and {dist.version}")
        installed[name] = dist.version
    if sys.platform == "darwin":       # make_dev_venv.sh: the Linux versions without `+cpu`
        wanted = {n: v.split("+")[0] for n, v in wanted.items()}
    extra = {n: v for n, v in installed.items() if n not in wanted}
    assert set(extra) <= {"pip"}, extra
    assert {n: installed.get(n) for n, v in wanted.items() if installed.get(n) != v} == {}


@pytest.mark.stack
def test_every_unmet_requirement_is_a_named_exclusion():
    """The curated set is LeRobot's closure minus EXACTLY the named exclusions: every requirement an
    installed package declares, and every extra asked for (by a package, or by the input: LeRobot's
    `dataset`, which no installed package names), is installed at a version it accepts, except the
    excluded names."""
    from importlib import metadata

    from packaging.markers import default_environment
    from packaging.requirements import Requirement

    dists = {norm(d.metadata["Name"]): d for d in metadata.distributions()}
    unmet, wrong = set(), {}
    pending = [(name, "") for name in dists] + asked_extras(ENGINE_IN)
    seen = set()
    while pending:
        name, extra = pending.pop()
        if (name, extra) in seen:
            continue
        seen.add((name, extra))
        env = dict(default_environment(), extra=extra)
        for line in dists[name].requires or []:
            req = Requirement(line)
            if req.marker is not None and not req.marker.evaluate(env):
                continue
            if req.marker is None and extra:
                continue       # an unconditional requirement was judged with extra ""
            target = norm(req.name)
            if target not in dists:
                unmet.add(target)
                continue
            if not req.specifier.contains(dists[target].version, prereleases=True):
                wrong[f"{name} -> {target}"] = (str(req.specifier), dists[target].version)
            pending.extend((target, e) for e in req.extras)
    assert wrong == {}
    assert unmet == set(exclusions())


@pytest.mark.stack
def test_the_stack_is_numpy_2_on_cpu_torch_with_the_shipped_detector():
    from importlib import metadata

    result = child("""
        import json, numpy, torch
        print(json.dumps({'numpy': numpy.__version__, 'cuda': torch.version.cuda,
                          'cuda_available': torch.cuda.is_available()}))
    """)
    assert result.returncode == 0, result.stderr[-4000:]
    report = json.loads(result.stdout.strip().splitlines()[-1])
    assert report["numpy"].startswith("2.") and report["cuda"] is None and report["cuda_available"] is False
    assert metadata.version("pupil-apriltags") == "1.0.4.post11"
    assert sys.version_info[:2] == (3, 13)


@pytest.mark.linux
def test_the_linux_leg_runs_the_pinned_cpython():
    assert ".".join(map(str, sys.version_info[:3])) == read_pin()["version"]


@pytest.mark.windows
def test_the_windows_leg_runs_the_pinned_base_isolated_on_its_pth():
    """The staged base is python.pin's build, and it sees only what its python313._pth lists:
    the standard library, the engine's site directory, the native app's import roots in this checkout
    (native/packaging/import_roots.py), then the proof's own paths (never the base's own site-packages,
    which holds the pip that staged it)."""
    assert ".".join(map(str, sys.version_info[:3])) == read_pin()["version"]
    home = Path(sys.executable).parent
    pth = (home / "python313._pth").read_text(encoding="utf-8").splitlines()
    entries = [line for line in pth if line and not line.startswith("#")]
    product, roots = entries[:3], entries[3:3 + len(import_roots.ROOTS)]
    assert product == ["Lib", "DLLs", r"..\site"]
    assert roots == import_roots.pth_lines(REPO)
    # A fresh interpreter (pytest and this module have put their own directories in front here).
    result = subprocess.run([sys.executable, "-I", "-c", "import importlib.util, json, os, sys; print(json.dumps("
                             "[sys.flags.isolated, sys.flags.no_user_site, importlib.util.find_spec('pip') is None,"
                             " [os.path.normcase(os.path.abspath(p)) for p in sys.path]]))"],
                            capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stderr
    isolated, no_user_site, no_pip, path = json.loads(result.stdout)
    assert (isolated, no_user_site) == (1, 1)
    assert no_pip, "the base's own Lib\\site-packages (the pip that staged the sites) is not on sys.path"
    assert path[:3 + len(roots)] == [os.path.normcase(os.path.abspath(home / entry)) for entry in product + roots]


@pytest.mark.windows
def test_the_windows_leg_runs_as_a_standard_user_on_the_prepared_root():
    """prepare_windows_leg.ps1 (run as the runner's administrator) wrote its evidence; this test runs
    as the temporary standard user: no administrator, the staged base read-only to it."""
    import ctypes

    evidence = json.loads(Path(os.environ["EDUBOTICS_WINDOWS_LEG_EVIDENCE"]).read_text(encoding="utf-8-sig"))
    assert evidence["schema"] == "edubotics-windows-leg/1"
    assert evidence["elevated"] is True
    root = Path(evidence["root"])
    for key in ("stage", "results", "work"):
        assert Path(evidence["directories"][key]).is_dir(), key
    assert ctypes.windll.shell32.IsUserAnAdmin() == 0
    assert os.environ.get("USERNAME", "").lower() == os.environ["EDUBOTICS_PROOF_USER"].lower()
    probe = Path(evidence["directories"]["stage"]) / "write-probe.tmp"
    with pytest.raises(PermissionError):
        probe.write_text("x", encoding="utf-8")
    assert root in Path(sys.executable).parents


@pytest.mark.windows
def test_the_windows_leg_opens_no_longer_path_than_a_school_pc(tmp_path):
    """What the smokes prove about a long account's name rests on it (``smokes/conftest.py``)."""
    evidence = json.loads(Path(os.environ["EDUBOTICS_WINDOWS_LEG_EVIDENCE"]).read_text(encoding="utf-8-sig"))
    assert evidence["long_paths"] == 0
    longest = tmp_path / ("x" * (259 - len(str(tmp_path)) - 1))
    longest.touch()
    with pytest.raises(FileNotFoundError):
        longest.with_name(longest.name + "x").touch()


# ---------------------------------------------------------------------------------------------
# depsfree: the platform-skip registry and the server suite's conftest that applies it

REGISTRY = REPO / "native" / "tests" / "platform_skips.json"
SERVER_CONFTEST = SERVER_ROOT / "test" / "conftest.py"
PACKAGE_ID = re.compile(r"^C\d-\d{2}[a-z]?$")
# What an entry of each kind carries beyond module, platforms, kind, reason and closes_by.
KIND_FIELDS = {"raises": {"raises"}, "xfail": {"tests"}, "skip": {"tests", "skip_because"},
               "skips_itself": {"tests"}}
# A registry skip runs nothing, so it proves nothing: only for a test whose run would cost the leg.
SKIP_BECAUSE = {"hangs", "kills_the_worker"}


@pytest.mark.depsfree
def test_the_platform_skip_registry_is_well_formed():
    doc = json.loads(REGISTRY.read_text(encoding="utf-8"))
    assert set(doc) == {"schema", "$comment", "entries", "import_skips", "must_run"}
    assert doc["schema"] == "edubotics-platform-skips/2"
    # The only imports a native leg may skip: ROS, which the native stack does not have.
    assert set(doc["import_skips"]) == {"cv_bridge", "sensor_msgs"}
    assert all(len(why.split()) >= 6 for why in doc["import_skips"].values())
    # C4-01's acceptance (3): the chunk engine's parity is proven, on the LeRobot the cloud runs (the fence).
    fence = (REPO / "native" / "tests" / "fence" / "test_server_on_lerobot051.py").read_text(encoding="utf-8")
    assert '"test_chunk_engine_parity.py"' in fence
    for module, why in doc["must_run"].items():
        assert (SERVER_ROOT / module).is_file() and len(why.split()) >= 6, module
    seen = set()
    for entry in doc["entries"]:
        module = entry["module"]
        kind = entry.get("kind")
        assert kind in KIND_FIELDS, (module, kind)
        assert set(entry) == {"module", "platforms", "kind", "reason", "closes_by"} | KIND_FIELDS[kind], module
        if kind == "skip":
            assert entry["skip_because"] in SKIP_BECAUSE, module
        assert re.fullmatch(r"test/test_\w+\.py", module), module
        assert (SERVER_ROOT / module).is_file(), module
        assert entry["platforms"] and set(entry["platforms"]) <= {"linux", "win32"}, module
        assert entry["platforms"] == sorted(set(entry["platforms"])), module
        assert len(entry["reason"].split()) >= 6, f"{module}: say why"
        for native, file, test in re.findall(r"(native/tests/)?(test_\w+\.py)::(test_\w+)", entry["reason"]):   # what runs there instead
            source = (REPO / native if native else SERVER_ROOT / "test") / file
            assert re.search(rf"^def {test}\b", source.read_text(encoding="utf-8"), re.M), test
        assert PACKAGE_ID.match(entry["closes_by"]) or entry["closes_by"] == "owner", module
        if kind == "raises":
            assert entry["raises"].startswith(("ModuleNotFoundError: ", "ImportError: ")), module
            ids = [(module, None)]
        else:
            assert entry["tests"] and entry["tests"] == sorted(set(entry["tests"])), module
            source = (SERVER_ROOT / module).read_text(encoding="utf-8")
            for test in entry["tests"]:
                assert re.fullmatch(r"(\w+::)?test\w*(\[[^\]]+\])?", test), (module, test)
                assert re.search(rf"def {test.split('::')[-1].split('[')[0]}\b", source), (module, test)
            ids = [(module, t) for t in entry["tests"]]
        for platform in entry["platforms"]:
            for key in ids:
                assert (platform, key) not in seen, (platform, key)
                seen.add((platform, key))


def _registry_project(tmp_path, entries, files, import_skips=None, must_run=None):
    """A scratch repository with the server suite's real conftest, a registry and test files."""
    test_dir = tmp_path / "physical_ai_tools" / "physical_ai_server" / "test"
    test_dir.mkdir(parents=True)
    (test_dir.parent / "setup.py").write_text("", encoding="utf-8")   # the rootdir, as in the repo
    (test_dir / "conftest.py").write_bytes(SERVER_CONFTEST.read_bytes())
    registry = tmp_path / "native" / "tests" / "platform_skips.json"
    guard = registry.with_name("tools") / "hang_guard.py"                    # which that conftest loads on Windows
    guard.parent.mkdir(parents=True)
    shutil.copy(REGISTRY.with_name("tools") / guard.name, guard)
    registry.write_text(json.dumps({"schema": "edubotics-platform-skips/2", "entries": entries,
                                    "import_skips": import_skips or {}, "must_run": must_run or {}}),
                        encoding="utf-8")
    for name, text in files.items():
        (test_dir / name).write_text(textwrap.dedent(text), encoding="utf-8")
    return test_dir.parent


def _run_env(native=True, diagnostics=None):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("EDUBOTICS_", "PYTEST_"))}
    if native:
        env["EDUBOTICS_NATIVE_STACK"] = "1"
    if diagnostics is not None:
        env["EDUBOTICS_PROOF_DIAGNOSTICS"] = str(diagnostics)
    return env


def _run(root, *args, native=True, quiet=True, paths=("test/",), diagnostics=None):
    command = [sys.executable, "-m", "pytest", *paths, "-rfEs", "-p", "no:cacheprovider", *args]
    if quiet:
        command.insert(3, "-q")
    return subprocess.run(command, cwd=root, env=_run_env(native, diagnostics), capture_output=True, text=True,
                          timeout=300)


def _entry(module, kind, **fields):
    return {"module": module, "platforms": [sys.platform], "kind": kind, "reason": "a reason of six words or more",
            "closes_by": "C5-05", **fields}


_FILES = {
    "test_ok.py": """
        def test_passes():
            assert True
    """,
    "test_unimportable.py": """
        import fcntl_not_here  # noqa: F401
        def test_never_runs():
            assert False
    """,
    "test_broken_here.py": """
        import pytest
        def test_fails_here():
            assert False
        @pytest.mark.parametrize("n", [1, 2])
        def test_param(n):
            assert False
        @pytest.mark.skipif(True, reason="its own skipif")
        def test_skips_itself():
            assert False
        def test_never_run_here():
            assert False
    """,
}
_GOOD = [
    _entry("test/test_unimportable.py", "raises", raises="ModuleNotFoundError: No module named 'fcntl_not_here'"),
    _entry("test/test_broken_here.py", "xfail", tests=["test_fails_here", "test_param"]),
    _entry("test/test_broken_here.py", "skip", tests=["test_never_run_here"], skip_because="hangs"),
    _entry("test/test_broken_here.py", "skips_itself", tests=["test_skips_itself"]),
]


@pytest.mark.depsfree
@pytest.mark.parametrize("workers", [[], ["-n", "2"]], ids=["serial", "xdist"])
def test_registered_skips_pass_and_the_header_names_them(tmp_path, workers):
    if workers:
        pytest.importorskip("xdist")
    result = _run(_registry_project(tmp_path, _GOOD, _FILES), *workers)
    assert result.returncode == 0, result.stdout + result.stderr
    summary = result.stdout.strip().splitlines()[-1]
    for count in ("1 passed", "3 skipped", "3 xfailed"):
        assert count in summary, result.stdout
    assert "platform_skips.json[test/test_unimportable.py]" in result.stdout
    header = _run(_registry_project(tmp_path / "h", _GOOD, _FILES), quiet=False)
    assert f"platform_skips.json: 4 entries for {sys.platform}" in header.stdout
    assert "pupil_apriltags: " in header.stdout


@pytest.mark.depsfree
def test_off_the_native_stack_the_registry_changes_nothing(tmp_path):
    """python-tests and the WSL images: without EDUBOTICS_NATIVE_STACK=1 no entry skips anything and
    no skip is judged (the registry once skipped 40 code-RPC tests in python-tests)."""
    files = {**_FILES, "test_plain_skip.py": """
        import pytest
        def test_skips():
            pytest.skip("for no registered reason")
    """}
    root = _registry_project(tmp_path, _GOOD, files, must_run={"test/test_ok.py": "a must-run module"})
    off = _run(root, "-v", "--continue-on-collection-errors", native=False, quiet=False)
    assert off.returncode == 1, off.stdout
    # The registered module fails to import and the registered tests fail, as without a registry.
    assert "ERROR test/test_unimportable.py" in off.stdout
    assert "test_broken_here.py::test_fails_here FAILED" in off.stdout
    assert "test_broken_here.py::test_param[1] FAILED" in off.stdout
    assert "platform_skips.json[" not in off.stdout and "skipped without" not in off.stdout
    assert _run(root, native=False, paths=("test/test_ok.py", "test/test_plain_skip.py")).returncode == 0
    header = _run(root, native=False, quiet=False, paths=("test/test_ok.py",))
    assert "platform_skips.json: off (EDUBOTICS_NATIVE_STACK is not 1)" in header.stdout
    assert header.returncode == 0


@pytest.mark.depsfree
@pytest.mark.parametrize("workers", [[], ["-n", "2"]], ids=["serial", "xdist"])
def test_the_run_fails_on_a_stale_or_a_missing_entry(tmp_path, workers):
    if workers:
        pytest.importorskip("xdist")
    cases = {
        "a module that imports now": [*_GOOD, _entry("test/test_ok.py", "raises", raises="ModuleNotFoundError: x")],
        "a module failing for another reason": [
            _entry("test/test_unimportable.py", "raises", raises="No module named 'other'"), *_GOOD[1:]],
        "a test its module no longer holds": [*_GOOD, _entry("test/test_ok.py", "xfail", tests=["test_renamed"])],
        "a module that is gone": [*_GOOD, _entry("test/test_gone.py", "skips_itself", tests=["test_x"])],
    }
    for number, (case, entries) in enumerate(cases.items()):
        result = _run(_registry_project(tmp_path / str(number), entries, _FILES), *workers)
        # 1: a test failed; 2: a collection error interrupted the run.
        assert result.returncode in (1, 2), (case, result.returncode, result.stdout + result.stderr)


_WRONG = {
    "test_now_passes.py": """
        def test_was_failing():
            assert True
    """,
    "test_now_skips.py": """
        import pytest
        def test_was_failing():
            pytest.skip("it skips instead")
    """,
    "test_runs_now.py": """
        def test_skipped_itself():
            assert True
    """,
}


@pytest.mark.depsfree
@pytest.mark.parametrize("workers", [[], ["-n", "2"]], ids=["serial", "xdist"])
def test_a_registered_prediction_that_does_not_hold_fails_the_run(tmp_path, workers):
    """An `xfail` entry is strict: its tests must FAIL there, and one that passes or skips fails the run.
    A `skips_itself` entry admits only the test's own skip: one that runs and passes fails the run."""
    if workers:
        pytest.importorskip("xdist")
    cases = {
        "an xfail test that passes": (_entry("test/test_now_passes.py", "xfail", tests=["test_was_failing"]),
                                      "[XPASS(strict)]"),
        "an xfail test that skips": (_entry("test/test_now_skips.py", "xfail", tests=["test_was_failing"]),
                                     "registered to fail on"),
        "a skips_itself test that passes": (_entry("test/test_runs_now.py", "skips_itself",
                                                   tests=["test_skipped_itself"]), "registered to skip itself on"),
    }
    for number, (case, (entry, words)) in enumerate(cases.items()):
        name = entry["module"].split("/")[1]
        files = {**_FILES, name: _WRONG[name]}
        result = _run(_registry_project(tmp_path / str(number), [*_GOOD, entry], files), *workers)
        assert result.returncode == 1, (case, result.stdout + result.stderr)
        assert words in result.stdout, (case, result.stdout)


@pytest.mark.depsfree
def test_an_entry_the_conftest_cannot_read_stops_the_run(tmp_path):
    """Unknown kinds are refused before any test runs, and so is a skip that does not say why."""
    test = "test/test_broken_here.py"
    xfail = _entry(test, "xfail", tests=["test_fails_here", "test_param"])
    cases = {
        "an unknown kind": _entry(test, "xpass", tests=["test_fails_here"]),
        "no kind": {k: v for k, v in xfail.items() if k != "kind"},
        "a skip without skip_because": _entry(test, "skip", tests=["test_never_run_here"]),
        "a skip for another reason": _entry(test, "skip", tests=["test_never_run_here"], skip_because="slow"),
        "a field of another kind": {**xfail, "raises": "ModuleNotFoundError: x"},
    }
    for number, (case, entry) in enumerate(cases.items()):
        result = _run(_registry_project(tmp_path / str(number), [*_GOOD[:1], entry], _FILES))
        output = result.stdout + result.stderr
        assert result.returncode == pytest.ExitCode.USAGE_ERROR, (case, result.returncode, output)
        assert f"platform_skips.json: {test}" in output, (case, output)
        assert "passed" not in output and "failed" not in output, (case, output)


_SKIPPING = {**_FILES, "test_plain_skip.py": """
    import pytest
    def test_skips():
        pytest.skip("for no registered reason")
""", "test_import_skip.py": """
    import pytest
    def test_allowed():
        pytest.importorskip("ros_module_not_here")
    def test_not_allowed():
        pytest.importorskip("lerobot_not_here")
"""}


@pytest.mark.depsfree
@pytest.mark.parametrize("workers", [[], ["-n", "2"]], ids=["serial", "xdist"])
def test_on_the_native_stack_only_registered_and_allowed_import_skips_pass(tmp_path, workers):
    if workers:
        pytest.importorskip("xdist")
    root = _registry_project(tmp_path, _GOOD, _SKIPPING, import_skips={"ros_module_not_here": "ROS"})
    result = _run(root, *workers)
    assert result.returncode == 1, result.stdout
    report = "\n".join(line for line in result.stdout.splitlines() if line.startswith("skipped without"))
    assert "test_plain_skip.py::test_skips" in report
    assert "test_import_skip.py::test_not_allowed" in report
    assert "test_import_skip.py::test_allowed" not in report
    assert "test_broken_here.py" not in report


@pytest.mark.depsfree
@pytest.mark.parametrize("workers", [[], ["-n", "2"]], ids=["serial", "xdist"])
def test_a_must_run_module_that_ran_no_test_fails_the_run(tmp_path, workers):
    if workers:
        pytest.importorskip("xdist")
    files = {**_FILES, "test_parity.py": """
        import pytest
        torch = pytest.importorskip("ros_module_not_here")
        def test_parity():
            assert True
    """, "test_parity_ok.py": """
        def test_parity():
            assert True
    """}
    allow = {"ros_module_not_here": "an allowed import skip"}
    skipped = _registry_project(tmp_path / "s", _GOOD, files, allow, {"test/test_parity.py": "acceptance (3)"})
    result = _run(skipped, *workers)
    assert result.returncode == 1 and "test/test_parity.py must run on the native stack" in result.stdout, \
        result.stdout
    runs = _registry_project(tmp_path / "r", _GOOD, files, allow, {"test/test_parity_ok.py": "acceptance (3)"})
    assert _run(runs, *workers).returncode == 0
    deselected = _run(runs, "-k", "not test_parity_ok", *workers)
    assert deselected.returncode == 1 and "must run on the native stack" in deselected.stdout
    # A run not asked to cover the module (the tower budget alone) does not judge it.
    assert _run(runs, *workers, paths=("test/test_ok.py",)).returncode == 0
    # Nor does a part of the suite that leaves it to another one (``--proof-part``); its own part does.
    tools = skipped.parents[1] / "native" / "tests" / "tools"
    shutil.copy(REGISTRY.with_name("tools") / "proof_parts.py", tools)
    two = {"server": {"parts": 2, "files": {"test_parity.py": 9}}}
    (tools.parent / "proof_times.json").write_text(json.dumps({"linux": two, "win32": two}), encoding="utf-8")
    its, another = [_run(skipped, f"--proof-part=server-{number}", *workers) for number in (1, 2)]
    assert its.returncode == 1 and "test/test_parity.py must run on the native stack" in its.stdout, its.stdout
    assert another.returncode == 0 and "test_parity.py" not in another.stdout, another.stdout


@pytest.mark.depsfree
@pytest.mark.parametrize("workers", [[], ["-n", "2"]], ids=["serial", "xdist"])
def test_a_must_run_test_that_skips_in_its_body_has_not_run(tmp_path, workers):
    """An allowed import skip INSIDE a test body reports a skipped call phase: that is no run."""
    if workers:
        pytest.importorskip("xdist")
    files = {**_FILES, "test_parity.py": """
        import pytest
        def test_parity():
            pytest.importorskip("ros_module_not_here")
    """}
    root = _registry_project(tmp_path, _GOOD, files, {"ros_module_not_here": "an allowed import skip"},
                             {"test/test_parity.py": "acceptance (3)"})
    result = _run(root, *workers)
    assert result.returncode == 1, result.stdout
    assert "test/test_parity.py must run on the native stack" in result.stdout, result.stdout
    assert "skipped without" not in result.stdout, result.stdout


@pytest.mark.depsfree
def test_a_partial_run_judges_only_what_it_ran(tmp_path):
    root = _registry_project(tmp_path, _GOOD, _FILES)
    for args in (["-k", "test_passes"], ["--deselect", "test/test_broken_here.py::test_fails_here"]):
        result = _run(root, *args)
        assert result.returncode == 0, (args, result.stdout + result.stderr)


# ---------------------------------------------------------------------------------------------
# depsfree: the server suite's diagnostics (EDUBOTICS_PROOF_DIAGNOSTICS, the Windows leg's): run
# 49104414649 printed its dots to [100%], never its summary, and was stopped at its bound, so every
# failure's details went with it. The conftest writes them as the run goes, and dumps the stacks of a
# process whose tests are done but which does not end.

_DIAGNOSED = {
    "test_a_failing.py": """
        import pytest

        @pytest.fixture
        def broken():
            raise RuntimeError("a planted setup error")

        def test_fails():
            assert 1 + 1 == 3, "a planted failure"

        def test_errors(broken):
            pass

        @pytest.mark.xfail(strict=True, reason="planted")
        def test_passes_although_strict():
            pass

        @pytest.mark.xfail(reason="planted")
        def test_passes_although_expected_to_fail():
            pass

        def test_skips_unregistered():
            pytest.skip("a planted skip")

        def test_subtest_fails(subtests):
            with subtests.test(msg="planted"):
                assert False, "a planted subtest failure"

        def test_passes():
            pass
    """,
    "test_b_written_already.py": """
        import os, pathlib, time

        WANTED = ("::test_fails [", "::test_errors [", "::test_passes_although_strict [",
                  "::test_passes_although_expected_to_fail [", "::test_skips_unregistered [", "[planted]")

        def test_every_earlier_failure_is_written_already():
            path = pathlib.Path(os.environ["EDUBOTICS_PROOF_DIAGNOSTICS"]) / "failures.txt"
            deadline, text = time.monotonic() + 60, ""
            while time.monotonic() < deadline:
                text = path.read_text(encoding="utf-8") if path.is_file() else ""
                if all(name in text for name in WANTED):
                    return
                time.sleep(0.05)
            raise AssertionError("not written while the run goes:\\n" + text)
    """,
}


def _summary_counts(output: str) -> str:
    return re.sub(r" in [\d.]+s.*$", "", output.strip().splitlines()[-1])


@pytest.mark.depsfree
@pytest.mark.parametrize("workers", [[], ["-n", "2"]], ids=["serial", "xdist"])
def test_every_failure_is_written_the_moment_it_happens(tmp_path, workers):
    """A failure, an error, an unexpected pass and a skip the registry refuses are in failures.txt
    while the run still goes (the planted test of the second file waits for them), with the outcome
    and the traceback; a passing test is not; the timeline says how far the session came."""
    if workers:
        pytest.importorskip("xdist")
    diag = tmp_path / "diag"
    root = _registry_project(tmp_path / "p", [], _DIAGNOSED)
    result = _run(root, *workers, diagnostics=diag)
    output = result.stdout + result.stderr
    assert result.returncode == 1, output
    assert "FAILED test/test_b_written_already.py" not in output, output
    text = (diag / "failures.txt").read_text(encoding="utf-8")
    for line, detail in (
            ("failed: test/test_a_failing.py::test_fails [", "a planted failure"),
            ("error in setup: test/test_a_failing.py::test_errors [", "a planted setup error"),
            ("passed although expected to fail (strict xfail): test/test_a_failing.py::test_passes_although_strict [",
             "[XPASS(strict)] planted"),
            ("passed although expected to fail: test/test_a_failing.py::test_passes_although_expected_to_fail [",
             "planted"),
            ("refused by platform_skips.json: test/test_a_failing.py::test_skips_unregistered [", "a planted skip"),
            ("subtest failed: test_subtest_fails [planted]: test/test_a_failing.py::test_subtest_fails [",
             "a planted subtest failure")):
        assert line in text and detail in text.split(line, 1)[1], (line, text)
    assert "::test_passes [" not in text and "test_b_written_already" not in text, text
    events = [ln.split(" ", 2)[2] for ln in text.splitlines() if ln.startswith("== ") and ": test/" not in ln]
    expected = ["the session started", "all 8 tests finished",
                *(["the test loop ended: every worker finished its session"] if workers else []),
                "the session finished (exit status 1)", "pytest unconfigured"]
    assert len(events) == len(expected) and all(map(str.startswith, events, expected)), events
    ends = sorted(p.name for p in diag.glob("session-end-*.txt"))
    assert ends == (["session-end-controller.txt", "session-end-gw0.txt", "session-end-gw1.txt"] if workers
                    else ["session-end-main.txt"]), ends
    # The diagnostics change no outcome.
    failing = ("test/test_a_failing.py",)
    plain = _run(root, *workers, paths=failing)
    diagnosed = _run(root, *workers, paths=failing, diagnostics=tmp_path / "again")
    assert _summary_counts(plain.stdout) == _summary_counts(diagnosed.stdout), (plain.stdout, diagnosed.stdout)


@pytest.mark.depsfree
def test_the_diagnostics_are_off_without_the_directory_or_the_native_stack(tmp_path):
    root = _registry_project(tmp_path / "p", [], _DIAGNOSED)
    diag = tmp_path / "diag"
    result = _run(root, native=False, diagnostics=diag, paths=("test/test_a_failing.py",))
    assert result.returncode == 1, result.stdout + result.stderr
    assert not diag.exists()


_HANGING = {
    "test_hangs.py": """
        import sys, threading

        def planted_wait_forever(event=threading.Event()):
            event.wait()

        def test_leaves_a_thread_that_never_ends():
            sys.modules["conftest"]._HANG_DUMP_EVERY_S = 0.5
            threading.Thread(target=planted_wait_forever, name="planted-forever").start()
    """,
}


@pytest.mark.depsfree
@pytest.mark.parametrize("workers", [[], ["-n", "2"]], ids=["serial", "xdist"])
def test_a_process_that_does_not_end_after_its_tests_is_dumped(tmp_path, workers):
    """A non-daemon thread keeps the interpreter from exiting after pytest is done: its process lists
    the thread and then dumps every thread's stack, a run without workers from inside its interpreter's
    exit (threading._shutdown), which never ends. A worker so stuck is stopped by pytest-xdist's node
    teardown, and its dumps are kept."""
    if workers:
        pytest.importorskip("xdist")
    diag = tmp_path / "diag"
    root = _registry_project(tmp_path / "p", [], _HANGING)
    command = [sys.executable, "-m", "pytest", "test/", "-q", "-p", "no:cacheprovider", *workers]
    wanted = ("in planted_wait_forever",) + (() if workers else ("in _shutdown",))

    def dumped():
        found = [p for p in diag.glob("session-end-*.txt") if "planted-forever" in p.read_text(encoding="utf-8")]
        return found, found[0].read_text(encoding="utf-8") if found else ""

    with open(tmp_path / "out.txt", "wb") as out:
        proc = subprocess.Popen(command, cwd=root, env=_run_env(diagnostics=diag), stdout=out,
                                stderr=subprocess.STDOUT)
    try:
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline and not all(w in dumped()[1] for w in wanted):
            time.sleep(0.1)
        if workers:
            proc.wait(timeout=120)   # pytest-xdist's node teardown stops the stuck worker after its own wait
    finally:
        if proc.poll() is None:
            proc.kill()
        proc.wait(timeout=60)
    files, text = dumped()
    names = {"session-end-gw0.txt", "session-end-gw1.txt"} if workers else {"session-end-main.txt"}
    assert len(files) == 1 and files[0].name in names, files
    assert "NON-DAEMON 'planted-forever'" in text and "Timeout (" in text, text
    assert all(w in text for w in wanted), text
    assert "pytest unconfigured" in (diag / "failures.txt").read_text(encoding="utf-8")
