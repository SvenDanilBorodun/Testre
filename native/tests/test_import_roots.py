# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The native app's import roots (spec C, C4-05): ONE list, ``native/packaging/import_roots.py::ROOTS``, which
``make_dev_venv.sh`` writes into a ``.pth`` and ``stage_base.ps1`` into ``python313._pth``.

* The list: repository-relative directories that exist and hold a package, none of them ``compat_ros`` or inside
  it (Appendix 1 A1 rule 1); the writer refuses anything ``site`` or ``getpath`` would read otherwise.
* The dev venv's writer, RUN in a fresh venv: ONE ``.pth`` with exactly the roots, after which ``python -I`` finds
  the engine's packages and still no ``rclpy``; refused outside a venv.
* Both scripts call the writer as this file pins it, and the stage puts its lines right after the product's
  three and holds the interpreter's ``sys.path`` to them. PowerShell does not run here (stage_base.ps1 is only
  read); what proves the stage's lines on a real interpreter is the Windows leg's
  ``test_stack_lock.py::test_the_windows_leg_runs_the_pinned_base_isolated_on_its_pth``, and the robot tier's
  real command line runs on such an interpreter in ``test_robot_tier_boot.py``.
"""

from __future__ import annotations

import ast
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import sysconfig

import pytest

REPO = Path(__file__).resolve().parents[2]
PACKAGING = REPO / "native" / "packaging"
WRITER = PACKAGING / "import_roots.py"
sys.path[:0] = [str(PACKAGING), str(REPO / "native" / "engine")]
import edubotics_sources  # noqa: E402
import import_roots  # noqa: E402

CHILD_TIMEOUT_S = 120   # a venv was created in 0.4 s, an interpreter started in 0.05 s on a workstation


def _venv_python(venv: Path) -> Path:
    return venv / ("Scripts" if sys.platform == "win32" else "bin") / ("python.exe" if sys.platform == "win32"
                                                                       else "python")


@pytest.mark.depsfree
def test_the_list_is_existing_packages_and_never_the_shim():
    assert import_roots.ROOTS == ("native/engine", "native/armlink", "native/protocol", "native/capture", "native/sandbox",
                                   "native/host")
    assert len(set(import_roots.ROOTS)) == len(import_roots.ROOTS)
    lines = import_roots.pth_lines(REPO)
    assert lines == [str(REPO / "native" / name) for name in ("engine", "armlink", "protocol", "capture", "sandbox", "host")]
    for line in lines:
        assert "compat_ros" not in Path(line).parts


# What an ``import`` finds in the directories on the two paths, and nowhere else: the roots' names on every interpreter of the
# app, the robot tier's own (``edubotics_sources.ROBOT_TIER_PATHS``) once ``bootstrap.install()`` ran.
ROOT_NAMES = {
    "native/engine": {"compat_ros", "edubotics_idl", "edubotics_proc", "edubotics_robot", "edubotics_runtime",
                      "edubotics_sources", "edubotics_station"},
    "native/armlink": {"edubotics_armlink"},
    "native/protocol": {"arm_spec", "bp_schema", "edubotics_boardproto", "fuzz", "reference_paths", "render", "vectors"},
    "native/capture": {"edubotics_capture"}, "native/sandbox": {"edubotics_sandbox"},
    "native/host": {"edubotics_host"}}
TIER_NAMES = {
    edubotics_sources.SERVER_PACKAGE_PARENT: {"config", "launch", "physical_ai_server", "resource", "setup", "test"},
    edubotics_sources.ARM_CONTAINER: {
        "activation_agent", "calibrate_collision_currents", "camera_ingest_node", "feetech_arm_node", "feetech_bus",
        "feetech_geometry", "identify_arm", "overlays", "scene_camera_node", "scene_split"}}


def importable(directory: Path, hiding: bool = False) -> set:
    """The top-level names ``directory`` answers for once it is on ``sys.path``; ``hiding``: those that hide the same name
    behind them. A folder without ``__init__.py`` does not: Python takes it only when nothing else has the name."""
    names = {path.stem for path in directory.glob("*.py")}
    folders = {path.name for path in directory.iterdir()
               if path.is_dir() and not (hiding and not (path / "__init__.py").exists())}
    return {name for name in names | folders if name.isidentifier() and name != "__pycache__"}


@pytest.mark.depsfree
def test_a_root_brings_the_names_it_is_there_for_and_hides_no_other():
    """One more file in a root is one more name in every process of the app. A new one is written down here, and is nobody
    else's: not the standard library's, not the shim's, not another of our directories'."""
    brought = {root: importable(REPO / root) for root in (*import_roots.ROOTS, *edubotics_sources.ROBOT_TIER_PATHS)}
    assert brought == ROOT_NAMES | TIER_NAMES
    everything = [name for names in brought.values() for name in names]
    everything += importable(REPO / "native" / "engine" / "compat_ros")
    assert sorted(everything) == sorted(set(everything)), "a name two directories answer for"
    hiding = set().union(*(importable(REPO / root, hiding=True) for root in brought))
    assert not hiding & (set(sys.stdlib_module_names) | {"test"})


@pytest.mark.stack
def test_no_installed_package_has_a_name_of_ours():
    """A root stands behind the locked packages on the path, a directory of the robot tier before them."""
    from importlib import metadata

    ours = set().union(*ROOT_NAMES.values(), *TIER_NAMES.values())
    assert not ours & set(metadata.packages_distributions())


@pytest.mark.depsfree
def test_the_arm_link_is_a_command_of_the_product_s_python(tmp_path):
    """``python -I -m edubotics_armlink`` as the station starts it: found on an interpreter whose path holds the roots and
    nothing else of ours. Without a handle it refuses with spec B's code."""
    source = (f"import runpy, sys; sys.path += {import_roots.pth_lines(REPO)!r}; "
              "runpy.run_module('edubotics_armlink', run_name='__main__', alter_sys=True)")
    for own, code in (([], 2), (["--ipc-handle", "987654"], 3)):
        child = subprocess.run([sys.executable, "-X", "utf8", "-I", "-c", source, *own], capture_output=True, text=True,
                               timeout=CHILD_TIMEOUT_S, cwd=tmp_path)
        assert child.returncode == code, child.stderr


# A child's source that loads the entry point of one of the app's processes, or a part that leans on another root.
RUNS_THE_APP = re.compile(r"import edubotics_(?:station|robot|armlink)\.__main__|from edubotics_(?:station|robot|armlink)"
                          r"(?:\.__main__ import| import [^\n]*__main__)|(?:import|from) edubotics_[^\n]*(?:arm_bridge|board_finding)")


def children_with_a_list_of_their_own(source: str) -> list:
    """The lines of a test module whose child runs a process of the app on another path than ``product_path``'s: the child
    finds the roots nobody named through a developer's own ``.pth``, and nowhere else."""
    tree, wrong = ast.parse(source), []
    parents = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
    prose = {statement.value for statement in ast.walk(tree) if isinstance(statement, ast.Expr)}
    for node in ast.walk(tree):
        if not isinstance(node, ast.Constant) or not isinstance(node.value, str) or node in prose \
                or not RUNS_THE_APP.search(node.value):
            continue
        whole = node
        while isinstance(parents.get(whole), (ast.BinOp, ast.JoinedStr, ast.FormattedValue)):
            whole = parents[whole]
        if "product_path." not in ast.unparse(whole):
            wrong.append(node.lineno)
    return wrong


@pytest.mark.depsfree
def test_a_child_that_runs_the_app_takes_its_path_from_the_one_list():
    """GitHub's Linux leg has no ``.pth`` of ours: three tests passed on every developer's PC and nowhere else, since their
    children named ``native/engine`` and the station had begun to need a second root (C4-09)."""
    here = Path(__file__).resolve()
    found = {path.relative_to(here.parent).as_posix(): lines for path in here.parent.rglob("*.py") if path != here
             if (lines := children_with_a_list_of_their_own(path.read_text("utf-8")))}
    # Its children are cases of one table that a function puts behind the path; ``engine_child`` is given the roots.
    assert set(found) == {"test_network_trust.py"}, found
    assert "[*product_path.ROOTS, SERVER]" in (here.parent / "test_network_trust.py").read_text("utf-8")


@pytest.mark.depsfree
@pytest.mark.parametrize("source, seen", [
    ('X = """\nimport sys\nsys.path.insert(0, sys.argv[1])\nfrom edubotics_station import __main__ as station\n"""', True),
    ('code = f"import sys; sys.path[:0] = {roots!r}\\nfrom edubotics_robot.__main__ import main"', True),
    ('X = "a" + "from edubotics_robot import bootstrap, __main__ as tier"', True),
    ('X = "from edubotics_robot.arm_bridge import driver"', True), ('X = "from edubotics_robot import bootstrap"', False),
    ('X = product_path.CODE + """\nfrom edubotics_armlink.__main__ import main\n"""', False),
    ('"""It runs ``edubotics_robot.__main__``."""\nX = 1', False), ('from edubotics_station import __main__ as station', False)])
def test_the_scan_sees_each_child_with_a_list_of_its_own(source, seen):
    assert bool(children_with_a_list_of_their_own(source)) is seen


@pytest.mark.depsfree
@pytest.mark.parametrize("root, reason", [
    ("native/engine/compat_ros", "names compat_ros"),
    ("native/engine/compat_ros/rclpy", "names compat_ros"),
    ("native/../native/engine", "not a repository-relative path"),
    ("/native/engine", "not a repository-relative path"),
    ("native\\engine", "not a repository-relative path"),
    (" native/engine", "not a repository-relative path"),
    ("native/nowhere", "is no directory"),
    ("native/packaging", "holds no package"),
])
def test_the_writer_refuses_a_root_it_must_not_write(root, reason):
    with pytest.raises(import_roots.Refused, match=reason):
        import_roots.pth_lines(REPO, roots=(root,))


@pytest.mark.depsfree
@pytest.mark.parametrize("name", ["with#hash", "with\nbreak", "with\rreturn"])
def test_the_writer_refuses_a_checkout_a_path_file_would_cut(tmp_path, name):
    """``getpath`` cuts a ``._pth`` line at its first ``#``; a line break splits a line in two. Judged before the
    directory is looked at, so none is created."""
    with pytest.raises(import_roots.Refused, match="would not survive a path file"):
        import_roots.pth_lines(tmp_path / name)


@pytest.mark.depsfree
def test_the_dev_venv_writer_refuses_outside_a_venv_and_writes_nothing(tmp_path):
    with pytest.raises(import_roots.Refused, match="not a venv"):
        import_roots.write_pth(tmp_path, in_venv=False)
    assert list(tmp_path.iterdir()) == []


def runs_on_a_pth_file() -> bool:
    """This interpreter's path comes from a ``._pth`` beside it (the staged base, ``stage_base.ps1``)."""
    return any(Path(sys.executable).parent.glob("*._pth"))


@pytest.mark.depsfree
def test_the_dev_venv_gets_one_pth_and_python_i_finds_the_engine_and_no_rclpy(tmp_path):
    """RUN: a fresh venv, the writer as make_dev_venv.sh calls it, then ``python -I`` in that venv. A venv made
    from a base that runs on a ``._pth`` is no venv at all (CPython 3.13's ``getpath.py``: the ``._pth`` beside the
    base's library, or beside the executable the venv's points at, makes the base ``home`` - ``sys.prefix`` and
    ``sys.base_prefix`` - and turns ``site``, which activates a venv and reads its ``.pth`` files, off), so there
    the writer refuses it, the base's ``._pth`` carrying the roots itself (the Windows leg; simulated on POSIX with
    ``bin/python3.13._pth``)."""
    venv = tmp_path / "venv"
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(venv)], check=True, timeout=CHILD_TIMEOUT_S)
    python = _venv_python(venv)
    written = subprocess.run([str(python), "-I", str(WRITER), "--write-pth"], capture_output=True, text=True,
                             timeout=CHILD_TIMEOUT_S)
    if runs_on_a_pth_file():
        inert = subprocess.run([str(python), "-I", "-c", "import sys; print(sys.flags.no_site, "
                                "sys.prefix == sys.base_prefix)"], capture_output=True, text=True,
                               timeout=CHILD_TIMEOUT_S)
        assert inert.stdout.split() == ["1", "True"], inert.stdout + inert.stderr
        assert written.returncode == 1 and written.stderr.startswith("import_roots: refused: not a venv"), \
            written.stderr
        assert not list(venv.rglob("*.pth"))
        return
    assert written.returncode == 0, written.stderr
    probe = ("import importlib.util, json, sys, sysconfig\n"
             "print(json.dumps([sys.flags.isolated, sysconfig.get_path('purelib'),\n"
             "    {n: getattr(importlib.util.find_spec(n), 'origin', None) for n in sys.argv[1:]}]))\n")
    result = subprocess.run([str(python), "-X", "utf8", "-I", "-c", probe, "edubotics_robot", "edubotics_proc",
                             "edubotics_armlink", "edubotics_boardproto", "edubotics_sandbox", "edubotics_host", "rclpy", "compat_ros"], capture_output=True, text=True, timeout=CHILD_TIMEOUT_S,
                            cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    isolated, purelib, found = json.loads(result.stdout)
    assert isolated == 1
    pth = [p for p in Path(purelib).iterdir() if p.suffix == ".pth"]
    assert pth == [Path(purelib) / import_roots.PTH_NAME]
    assert pth[0].read_text(encoding="utf-8").splitlines() == import_roots.pth_lines(REPO)
    engine = REPO / "native" / "engine"
    assert Path(found["edubotics_robot"]) == engine / "edubotics_robot" / "__init__.py"
    assert Path(found["edubotics_proc"]) == engine / "edubotics_proc" / "__init__.py"
    for name, root in (("edubotics_armlink", "armlink"), ("edubotics_boardproto", "protocol"), ("edubotics_sandbox", "sandbox"),
                       ("edubotics_host", "host")):
        assert Path(found[name]) == REPO / "native" / root / name / "__init__.py"
    assert found["rclpy"] is None and found["compat_ros"] is None   # a namespace package at most, never rclpy


@pytest.mark.depsfree
def test_make_dev_venv_writes_the_roots_with_the_venvs_interpreter_after_its_install():
    script = (PACKAGING / "make_dev_venv.sh").read_text(encoding="utf-8")
    code = [line.strip() for line in script.splitlines() if line.strip() and not line.lstrip().startswith("#")]
    call = '"$py" -I native/packaging/import_roots.py --write-pth'
    assert code.count(call) == 1
    install = next(i for i, line in enumerate(code) if line.startswith('"$UV" pip install --python "$py"'))
    assert code.index(call) == install + 1, "the roots are written right after the venv's packages"
    assert "PYTHONPATH" not in script and ".pth" not in "\n".join(code), "no other path file, no PYTHONPATH"


@pytest.mark.depsfree
def test_the_stage_writes_the_roots_after_the_product_lines_and_probes_them():
    stage = (PACKAGING / "stage_base.ps1").read_text(encoding="utf-8-sig")
    code = [line.strip() for line in stage.splitlines() if line.strip() and not line.lstrip().startswith("#")]
    assert "if (-not $SourceRoot) { $SourceRoot = [IO.Path]::GetFullPath((Join-Path $Packaging '..\\..')) }" in code
    read = "$rootLines = @(& $python -I (Join-Path $Packaging 'import_roots.py') --pth-lines $SourceRoot)"
    assert code.count(read) == 1
    assert code[code.index(read) + 1].startswith("if ($LASTEXITCODE -ne 0 -or $rootLines.Count -eq 0) { throw ")
    product = code.index("$lines = @('# The native app''s interpreter path (native/packaging/stage_base.ps1): "
                         "the standard library and the engine.') + $ProductPth")
    assert code[product + 1:product + 3] == [
        "$lines += '# The native app''s import roots (native/packaging/import_roots.py).'", "$lines += $rootLines"]
    assert read in code[:product], "the lines are read before the _pth is written"
    assert code.index("$lines += $rootLines") < code.index("if ($TestLock -or $ProofPath.Count -gt 0) {")
    assert ("$expected = @('1') + ($ProductPth | ForEach-Object { [IO.Path]::GetFullPath((Join-Path $baseDir $_)) })"
            " + ($rootLines | ForEach-Object { [IO.Path]::GetFullPath($_) })") in code
    assert "sys.path[:int(sys.argv[1])]], sep=chr(10))' ($ProductPth.Count + $rootLines.Count)" in stage


@pytest.mark.depsfree
def test_the_stage_gives_the_capture_process_an_interpreter_of_its_own():
    """Its path is written down whole, and a start of it is held to exactly that; every file beside it is the base's.
    ``test_capture_sites.py`` asks it what it loads, on the Windows leg."""
    stage = (PACKAGING / "stage_base.ps1").read_text(encoding="utf-8-sig")
    code = [line.strip() for line in stage.splitlines() if line.strip() and not line.lstrip().startswith("#")]
    assert "$CaptureInterpreter = @('python.exe', 'python3.dll', 'python313.dll', 'vcruntime140.dll', 'vcruntime140_1.dll')" in code
    assert "$sites['capture'] = @{ lock = $CaptureLock; dir = (Join-Path $Destination 'site-capture') }" in code
    assert "if (-not $CaptureLock) { $CaptureLock = Join-Path $Packaging 'requirements-capture.win.lock' }" in code
    lines = next(line for line in code if line.startswith("$capturePth = "))
    assert lines == ("$capturePth = @(('..\\{0}\\Lib' -f $pin.archive_root), ('..\\{0}\\DLLs' -f $pin.archive_root), "
                     "'..\\site-capture') + $captureRoots")
    assert "..\\site'" not in lines and "site-test" not in lines
    copied = "foreach ($name in $CaptureInterpreter) { Copy-Item -LiteralPath (Join-Path $baseDir $name) -Destination $captureDir -ErrorAction Stop }"
    held = next(line for line in code if line.startswith("if (($probe -join '|') -ne ($expected -join '|'))"))
    assert code.index(copied) < code.index(lines) < code.index(held) and " { throw " in held


@pytest.mark.depsfree
def test_the_writer_prints_the_capture_process_s_lines():
    result = subprocess.run([sys.executable, "-I", str(WRITER), "--capture-pth-lines", str(REPO)], capture_output=True,
                            text=True, timeout=CHILD_TIMEOUT_S)
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [os.path.join(str(REPO), "native", name) for name in ("engine", "capture")]


@pytest.mark.depsfree
def test_the_writer_prints_the_stage_lines_for_a_given_checkout():
    result = subprocess.run([sys.executable, "-I", str(WRITER), "--pth-lines", str(REPO)], capture_output=True,
                            text=True, timeout=CHILD_TIMEOUT_S)
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [os.path.join(str(REPO), "native", name)
                                          for name in ("engine", "armlink", "protocol", "capture", "sandbox", "host")]
    refused = subprocess.run([sys.executable, "-I", str(WRITER), "--pth-lines", str(REPO / "native")],
                             capture_output=True, text=True, timeout=CHILD_TIMEOUT_S)
    assert refused.returncode == 1 and refused.stdout == ""
    assert refused.stderr.startswith("import_roots: refused: ")


# ── what each root may lean on, asked of an interpreter that has nothing else ──────────────────────────────────────────

# Who may import whom. The tests of the engine and the processes they start have the engine's root alone, on GitHub's machines;
# in the dev venv the path file names every root, and there nobody sees what a root takes from another one.
LEANS_ON = {"native/engine": ["native/engine", "native/armlink", "native/protocol"], "native/armlink": ["native/armlink", "native/protocol"],
            "native/protocol": ["native/protocol"], "native/capture": ["native/capture", "native/engine"],
            "native/sandbox": ["native/sandbox", "native/engine"], "native/host": ["native/host", "native/engine"]}
# The robot tier's own: these lean on what ``bootstrap.install()`` brings as well, today's node, driver and camera ingest and
# the shim, and that is on the path of no other process. Who else imports one takes the station or the sandbox down with it.
THE_TIERS_OWN = ("edubotics_robot.arm_bridge", "edubotics_robot.capture_ingest")
BOOTED = set().union(importable(REPO / "native" / "engine" / "compat_ros"), *TIER_NAMES.values())
IMPORT_ALL = """
import importlib, pkgutil, sys
for package in sys.argv[1:]:
    for found in pkgutil.walk_packages(getattr(importlib.import_module(package), "__path__", ()), package + "."):
        if not found.name.endswith(".__main__"):
            try:
                importlib.import_module(found.name)
            except ImportError as error:
                if error.name not in ("_winapi", "msvcrt"):          # Windows' own, on another platform
                    print(found.name, error.name)
"""


def _packages(root: str) -> list[str]:
    return sorted(path.parent.name for path in (REPO / root).glob("*/__init__.py"))


def _staged_interpreter(folder: Path, roots: list[str]) -> Path:
    """An interpreter that reads its path as the product's does, from a ``._pth`` beside it: no ``site``, so no ``.pth`` of
    anybody, and exactly these roots of the app. CPython's ``getpath.py`` does so on every platform; on Windows the base's
    library is found beside it, on POSIX it is named."""
    venv = folder / "staged"
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(venv)], check=True, timeout=CHILD_TIMEOUT_S)
    packages = [path for path in sys.path if Path(path).name in ("site-packages", "dist-packages")]
    lines = [sysconfig.get_path("stdlib"), sysconfig.get_config_var("DESTSHARED"), *packages, *roots]
    for name in ("python", "python3", f"python3.{sys.version_info[1]}"):
        (venv / "bin" / f"{name}._pth").write_text("\n".join(filter(None, lines)) + "\n", encoding="utf-8")
    return _venv_python(venv)


def _asked(python: Path, *command: str, **how) -> subprocess.CompletedProcess:
    return subprocess.run([str(python), "-X", "utf8", "-I", *command], capture_output=True, text=True, encoding="utf-8",
                          timeout=CHILD_TIMEOUT_S, **how)


@pytest.mark.stack
@pytest.mark.skipif(sys.platform == "win32", reason="a program of Windows' own finds its DLL beside itself; there every test "
                                                    "runs on the staged interpreter")
@pytest.mark.parametrize("root", LEANS_ON)
def test_a_root_loads_with_what_it_may_lean_on_and_nothing_else(tmp_path, root):
    python = _staged_interpreter(tmp_path, [str(REPO / one) for one in LEANS_ON[root]])
    alone = _asked(python, "-c", "import sys; print(sys.flags.no_site, *sys.path[-len(sys.argv[1:]):], sep=chr(10))", *LEANS_ON[root])
    assert alone.stdout.split("\n")[:-1] == ["1", *(str(REPO / one) for one in LEANS_ON[root])], alone.stderr
    loaded = _asked(python, "-c", IMPORT_ALL, *(name for name in _packages(root) if name != import_roots.SHIM))
    lacking = dict(line.split(" ", 1) for line in loaded.stdout.splitlines())
    assert loaded.returncode == 0, loaded.stderr
    whose = {name: [own for own in THE_TIERS_OWN if f"{name}.".startswith(f"{own}.")] for name in lacking}
    assert all(whose.values()) and set(lacking.values()) <= BOOTED, lacking
    assert sorted({own for owns in whose.values() for own in owns}) == (
        sorted(THE_TIERS_OWN) if root == "native/engine" else []), "one that loads alone is nobody's own"


@pytest.mark.stack
@pytest.mark.skipif(sys.platform == "win32", reason="there every test runs on the staged interpreter, and the tier for real")
def test_the_tier_s_own_modules_load_with_what_its_boot_brings_and_nothing_else(tmp_path):
    python = _staged_interpreter(tmp_path, [str(REPO / one) for one in LEANS_ON["native/engine"]])
    loaded = _asked(python, "-c", "from edubotics_robot import bootstrap\nbootstrap.install()\n" + IMPORT_ALL, *THE_TIERS_OWN)
    assert (loaded.returncode, loaded.stdout) == (0, ""), loaded.stdout + loaded.stderr


@pytest.mark.stack
@pytest.mark.skipif(sys.platform == "win32", reason="there every test runs on the staged interpreter, and starts them for real")
def test_the_apps_children_start_with_the_roots_the_product_stages(tmp_path, monkeypatch):
    """Their own command lines, each up to its own first word. The broker needs a root its starter does without."""
    monkeypatch.syspath_prepend(str(REPO / "native" / "engine"))
    from edubotics_proc import sandbox
    from edubotics_robot import sidecar
    from edubotics_station import capture_adapter, supervisor
    commands = {"robot tier": supervisor.tier_argv(0, 0, False), "sandbox": sandbox.broker_argv(0, "x"),
                "sidecar": sidecar.child_argv(), "capture": capture_adapter.Capture().argv(0, 0)}
    environment = {name: value for name, value in os.environ.items() if not name.startswith(("EDUBOTICS_", "CODE_", "PYTHON"))}

    def said(name: str) -> str:
        command = commands[name]
        return _asked(python, *command[command.index("-I") + 1:], env=environment, stdin=subprocess.DEVNULL).stderr
    python = _staged_interpreter(tmp_path, import_roots.pth_lines(REPO))
    assert "refusing to start: the parent did not hand over" in said("robot tier")
    assert "ChannelError: fd 0 is not a socket" in said("sandbox")
    assert "refusing to start: --native needs the internal secret" in said("sidecar")
    python = _staged_interpreter(tmp_path / "engine", [str(REPO / "native" / "engine")])
    assert "No module named" in said("sandbox") and "refusing to start" in said("robot tier"), "the control"
    assert "No module named" in said("capture"), "the control"
    python = _staged_interpreter(tmp_path / "capture", import_roots.pth_lines(REPO, import_roots.CAPTURE_ROOTS))
    assert "edubotics_capture: refusing to start" in said("capture"), "its own interpreter has its own roots alone"


def _imports_of(text: str) -> set[str]:
    """Every name a module imports, dotted and in a function as well; a relative one begins with its dots."""
    found = set()
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.Import):
            found |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            found |= {f"{'.' * node.level}{node.module or ''}.{alias.name}" for alias in node.names}
        elif isinstance(node, ast.Call) and node.args and isinstance(node.args[0], ast.Constant) \
                and ast.unparse(node.func).rpartition(".")[2] in ("import_module", "__import__"):
            found.add(str(node.args[0].value))
    return found


def _leans_on_another(root: str, source: Path) -> dict:
    others = {name for other in import_roots.ROOTS if other not in LEANS_ON[root] for name in _packages(other)}
    return {path.relative_to(source).as_posix(): sorted(taken) for path in source.rglob("*.py")
            if (taken := {name.split(".")[0] for name in _imports_of(path.read_text(encoding="utf-8"))} & others)}


def _takes_the_tiers_own(source: Path) -> dict:
    """Who imports one of them or a part of it, by any of its names, and is not a part of it."""
    owns = {own.rpartition(".")[2] for own in THE_TIERS_OWN}
    return {path.relative_to(source).as_posix(): sorted(taken) for path in source.rglob("*.py")
            if not owns & set(path.relative_to(source).parent.parts)
            and (taken := {name for name in _imports_of(path.read_text(encoding="utf-8")) if owns & set(name.split("."))})}


@pytest.mark.depsfree
def test_no_root_imports_what_it_may_not_lean_on():
    """Also where only a function imports it, which the test above does not run."""
    assert set(LEANS_ON) == set(import_roots.ROOTS), "a new root says whom it leans on"
    assert {root: _leans_on_another(root, REPO / root) for root in LEANS_ON} == {root: {} for root in LEANS_ON}


@pytest.mark.depsfree
def test_only_the_boot_takes_the_tier_s_own():
    """The bridge's package loads anywhere, a part of it only after ``install()``; the ingest is taken there, in a function."""
    assert {root: _takes_the_tiers_own(REPO / root) for root in LEANS_ON} == {
        **{root: {} for root in LEANS_ON}, "native/engine": {"edubotics_robot/bootstrap.py": [
            "edubotics_robot.arm_bridge", "edubotics_robot.capture_ingest.NativeCameraIngest"]}}


@pytest.mark.depsfree
def test_only_the_tier_and_its_runtime_name_what_the_boot_brings():
    """Also in a function, which nobody runs until a student's PC does."""
    who = {path.relative_to(REPO / root).parts[0] for root in LEANS_ON for path in (REPO / root).rglob("*.py")
           if {name.split(".")[0] for name in _imports_of(path.read_text(encoding="utf-8"))} & BOOTED}
    assert who - {import_roots.SHIM} == {"edubotics_robot", "edubotics_runtime"}


@pytest.mark.depsfree
@pytest.mark.parametrize("planted, name", [
    ("def later():\n    from edubotics_robot.arm_bridge import driver\n", "edubotics_robot.arm_bridge.driver"),
    ("import edubotics_robot.arm_bridge.torque as torque\n", "edubotics_robot.arm_bridge.torque"),
    ("from edubotics_robot import arm_bridge\n", "edubotics_robot.arm_bridge"), ("from .arm_bridge import home\n", ".arm_bridge.home"),
    ("import importlib\nimportlib.import_module('edubotics_robot.arm_bridge.rail')\n", "edubotics_robot.arm_bridge.rail"),
    ("from edubotics_robot import capture_ingest\n", "edubotics_robot.capture_ingest")])
def test_a_planted_import_of_the_tier_s_own_is_seen(tmp_path, planted, name):
    (tmp_path / "edubotics_robot" / "arm_bridge").mkdir(parents=True)
    for inside in ("supervisor.py", "edubotics_robot/arm_bridge/home.py"):
        (tmp_path / inside).write_text("import json\n" + planted, encoding="utf-8")
    assert _takes_the_tiers_own(tmp_path) == {"supervisor.py": [name]}


@pytest.mark.depsfree
@pytest.mark.parametrize("planted", ["import edubotics_sandbox\n", "def later():\n    from edubotics_sandbox import broker\n",
                                     "import edubotics_sandbox.win_acl as acl\n"])
def test_a_planted_import_of_the_other_root_is_seen(tmp_path, planted):
    (tmp_path / "station").mkdir()
    (tmp_path / "station" / "supervisor.py").write_text("import json\n" + planted, encoding="utf-8")
    assert _leans_on_another("native/engine", tmp_path) == {"station/supervisor.py": ["edubotics_sandbox"]}
