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
  docstring says (scratch projects, serially and under pytest-xdist).

``stack`` tests need the stack itself (both legs of the proof workflow; a workstation's
``make_dev_venv.sh`` venv): the recorder closure imports in a child interpreter and loads none of
the excluded packages; the interpreter holds exactly its platform's locks; every requirement the
installed packages declare is met except exactly the named exclusions. ``windows`` / ``linux``
tests check each leg's interpreter against ``python.pin``.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "native" / "protocol"))
import reference_paths  # noqa: E402  (spec B §8.8: the one place naming today's product paths)

SERVER_ROOT = Path(reference_paths.abspath(reference_paths.SERVER_PACKAGE_PARENT))
PACKAGING = REPO / "native" / "packaging"
ENGINE_IN = PACKAGING / "requirements-engine.in"
CAPTURE_IN = PACKAGING / "requirements-capture.in"
TEST_IN = PACKAGING / "requirements-test.in"
PYTHON_PIN = PACKAGING / "python.pin"
LOCK_SCRIPT = REPO / ".github" / "scripts" / "python_locks.sh"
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

# Acceptance (1)'s exclusions, plus torchcodec (Rule §5; LeRobot 0.5.1 requires it on Linux x86-64).
EXCLUDED = {"rerun-sdk", "wandb", "cmake", "imageio-ffmpeg", "pynput", "evdev", "python-xlib", "torchcodec"}
# The import names of the excluded distributions: what must never be in sys.modules.
EXCLUDED_MODULES = {"rerun", "wandb", "cmake", "imageio_ffmpeg", "pynput", "evdev", "Xlib", "torchcodec"}
# The recorder's, Daten's and the cloud client's import closure on the stack (spec B's S7 probe,
# plus the server modules of those three paths that import without ROS).
CLOSURE = (
    "numpy", "torch", "torchvision", "av", "pyarrow", "pyarrow.parquet", "pyarrow.compute", "cv2",
    "pupil_apriltags", "huggingface_hub", "aiohttp", "cryptography.hazmat.primitives.ciphers.aead",
    "cryptography.hazmat.primitives.asymmetric.ec", "lerobot.datasets.utils",
    "lerobot.datasets.video_utils", "lerobot.datasets.compute_stats", "lerobot.datasets.lerobot_dataset",
    "physical_ai_server.data_processing.dataset_sync", "physical_ai_server.data_processing.v3_surgery",
    "physical_ai_server.data_processing.hf_token_crypto", "physical_ai_server.inference.chunk_engine",
    "physical_ai_server.inference.cloud_client",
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


def requirement_lines(path: Path) -> dict[str, str | None]:
    """name -> exact version (None when unpinned) of every requirement line of an input."""
    out = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        match = re.fullmatch(r"([A-Za-z0-9][A-Za-z0-9_.-]*)(?:==([0-9][0-9A-Za-z.+!-]*))?", line)
        assert match, f"{path.name}: only `name` or `name==version` lines, not {line!r}"
        out[norm(match[1])] = match[2]
    return out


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
        assert pins["lerobot"] == "0.5.1", plat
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
    assert set(named) == EXCLUDED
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
    assert "security release" in pin["patch_policy"] and "K21" in pin["patch_policy"]
    text = PYTHON_PIN.read_text(encoding="utf-8")
    assert "python.org" not in text and "embed" not in text.lower()
    assert "stage" not in json.dumps(sorted(pin)), "no stage and no active_stage key"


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
            try:
                importlib.import_module(name)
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
    installed package declares (its extras included where they are asked for) is installed at a
    version it accepts, except the excluded names."""
    from importlib import metadata

    from packaging.markers import default_environment
    from packaging.requirements import Requirement

    dists = {norm(d.metadata["Name"]): d for d in metadata.distributions()}
    unmet, wrong = set(), {}
    pending = [(name, "") for name in dists]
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
    assert unmet <= EXCLUDED, sorted(unmet - EXCLUDED)
    # LeRobot requires these five everywhere and torchcodec on Linux x86-64 (and macOS arm64, a
    # workstation's venv); pynput's own evdev and python-xlib are never asked for, pynput is absent.
    assert {"rerun-sdk", "wandb", "cmake", "imageio-ffmpeg", "pynput"} <= unmet
    assert ("torchcodec" in unmet) == (sys.platform != "win32")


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
    the standard library, the engine's site directory, then the proof's own paths (never the
    base's own site-packages, which holds the pip that staged it)."""
    assert ".".join(map(str, sys.version_info[:3])) == read_pin()["version"]
    home = Path(sys.executable).parent
    pth = (home / "python313._pth").read_text(encoding="utf-8").splitlines()
    product = [line for line in pth if line and not line.startswith("#")][:3]
    assert product == ["Lib", "DLLs", r"..\site"]
    # A fresh interpreter (pytest and this module have put their own directories in front here).
    result = subprocess.run([sys.executable, "-I", "-c", "import importlib.util, json, os, sys; print(json.dumps("
                             "[sys.flags.isolated, sys.flags.no_user_site, importlib.util.find_spec('pip') is None,"
                             " [os.path.normcase(os.path.abspath(p)) for p in sys.path]]))"],
                            capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stderr
    isolated, no_user_site, no_pip, path = json.loads(result.stdout)
    assert (isolated, no_user_site) == (1, 1)
    assert no_pip, "the base's own Lib\\site-packages (the pip that staged the sites) is not on sys.path"
    assert path[:3] == [os.path.normcase(os.path.abspath(home / entry)) for entry in product]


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


# ---------------------------------------------------------------------------------------------
# depsfree: the platform-skip registry and the server suite's conftest that applies it

REGISTRY = REPO / "native" / "tests" / "platform_skips.json"
SERVER_CONFTEST = SERVER_ROOT / "test" / "conftest.py"
PACKAGE_ID = re.compile(r"^C\d-\d{2}[a-z]?$")


@pytest.mark.depsfree
def test_the_platform_skip_registry_is_well_formed():
    doc = json.loads(REGISTRY.read_text(encoding="utf-8"))
    assert doc["schema"] == "edubotics-platform-skips/1"
    seen = set()
    for entry in doc["entries"]:
        module = entry["module"]
        kind = "raises" if "raises" in entry else "tests"
        assert set(entry) == {"module", "platforms", kind, "reason", "closes_by"}, module
        assert re.fullmatch(r"test/test_\w+\.py", module), module
        assert (SERVER_ROOT / module).is_file(), module
        assert entry["platforms"] and set(entry["platforms"]) <= {"linux", "win32"}, module
        assert entry["platforms"] == sorted(set(entry["platforms"])), module
        assert len(entry["reason"].split()) >= 6, f"{module}: say why"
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


def _registry_project(tmp_path, entries, files):
    """A scratch repository with the server suite's real conftest, a registry and test files."""
    test_dir = tmp_path / "physical_ai_tools" / "physical_ai_server" / "test"
    test_dir.mkdir(parents=True)
    (test_dir.parent / "setup.py").write_text("", encoding="utf-8")   # the rootdir, as in the repo
    (test_dir / "conftest.py").write_bytes(SERVER_CONFTEST.read_bytes())
    registry = tmp_path / "native" / "tests" / "platform_skips.json"
    registry.parent.mkdir(parents=True)
    registry.write_text(json.dumps({"schema": "edubotics-platform-skips/1", "entries": entries}), encoding="utf-8")
    for name, text in files.items():
        (test_dir / name).write_text(textwrap.dedent(text), encoding="utf-8")
    return test_dir.parent


def _run(root, *args, strict=True, quiet=True):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("EDUBOTICS_", "PYTEST_"))}
    if strict:
        env["EDUBOTICS_REQUIRE_REGISTERED_SKIPS"] = "1"
    command = [sys.executable, "-m", "pytest", "test/", "-rfEs", "-p", "no:cacheprovider", *args]
    if quiet:
        command.insert(4, "-q")
    return subprocess.run(command, cwd=root, env=env, capture_output=True, text=True, timeout=300)


def _entry(module, **kind):
    return {"module": module, "platforms": [sys.platform], "reason": "a reason of six words or more",
            "closes_by": "C5-05", **kind}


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
    """,
}
_GOOD = [
    _entry("test/test_unimportable.py", raises="ModuleNotFoundError: No module named 'fcntl_not_here'"),
    _entry("test/test_broken_here.py", tests=["test_fails_here", "test_param", "test_skips_itself"]),
]


@pytest.mark.depsfree
@pytest.mark.parametrize("workers", [[], ["-n", "2"]], ids=["serial", "xdist"])
def test_registered_skips_pass_and_the_header_names_them(tmp_path, workers):
    if workers:
        pytest.importorskip("xdist")
    result = _run(_registry_project(tmp_path, _GOOD, _FILES), *workers)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "1 passed" in result.stdout and "5 skipped" in result.stdout, result.stdout
    assert "platform_skips.json[test/test_unimportable.py]" in result.stdout
    header = _run(_registry_project(tmp_path / "h", _GOOD, _FILES), quiet=False)
    assert f"platform_skips.json: 2 entries for {sys.platform}" in header.stdout
    assert "pupil_apriltags: " in header.stdout


@pytest.mark.depsfree
@pytest.mark.parametrize("workers", [[], ["-n", "2"]], ids=["serial", "xdist"])
def test_the_run_fails_on_a_stale_or_a_missing_entry(tmp_path, workers):
    if workers:
        pytest.importorskip("xdist")
    cases = {
        "a module that imports now": [*_GOOD, _entry("test/test_ok.py", raises="ModuleNotFoundError: x")],
        "a module failing for another reason": [_entry("test/test_unimportable.py", raises="No module named 'other'"),
                                                *_GOOD[1:]],
        "a test its module no longer holds": [*_GOOD, _entry("test/test_ok.py", tests=["test_renamed"])],
        "a module that is gone": [*_GOOD, _entry("test/test_gone.py", tests=["test_x"])],
    }
    for number, (case, entries) in enumerate(cases.items()):
        result = _run(_registry_project(tmp_path / str(number), entries, _FILES), *workers)
        # 1: a test failed; 2: a collection error interrupted the run.
        assert result.returncode in (1, 2), (case, result.returncode, result.stdout + result.stderr)


@pytest.mark.depsfree
def test_an_unregistered_skip_fails_only_a_strict_run(tmp_path):
    files = {**_FILES, "test_plain_skip.py": """
        import pytest
        def test_skips():
            pytest.skip("for no registered reason")
        def test_import():
            pytest.importorskip("module_that_is_not_here")
    """}
    root = _registry_project(tmp_path, _GOOD, files)
    strict = _run(root)
    assert strict.returncode == 1 and "skipped without a platform_skips.json entry" in strict.stdout
    assert "test_plain_skip.py::test_skips" in strict.stdout and "::test_import" not in strict.stdout.split(
        "native/tests/platform_skips.json", 1)[1]
    assert _run(root, strict=False).returncode == 0


@pytest.mark.depsfree
def test_a_partial_run_judges_only_what_it_ran(tmp_path):
    root = _registry_project(tmp_path, _GOOD, _FILES)
    for args in (["-k", "test_passes"], ["--deselect", "test/test_broken_here.py::test_fails_here"]):
        result = _run(root, *args)
        assert result.returncode == 0, (args, result.stdout + result.stderr)
