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

import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

REPO = Path(__file__).resolve().parents[2]
PACKAGING = REPO / "native" / "packaging"
WRITER = PACKAGING / "import_roots.py"
sys.path.insert(0, str(PACKAGING))
import import_roots  # noqa: E402

CHILD_TIMEOUT_S = 120   # a venv was created in 0.4 s, an interpreter started in 0.05 s on a workstation


def _venv_python(venv: Path) -> Path:
    return venv / ("Scripts" if sys.platform == "win32" else "bin") / ("python.exe" if sys.platform == "win32"
                                                                       else "python")


@pytest.mark.depsfree
def test_the_list_is_existing_packages_and_never_the_shim():
    assert import_roots.ROOTS == ("native/engine", "native/capture")
    assert len(set(import_roots.ROOTS)) == len(import_roots.ROOTS)
    lines = import_roots.pth_lines(REPO)
    assert lines == [str(REPO / "native" / "engine"), str(REPO / "native" / "capture")]
    for line in lines:
        assert "compat_ros" not in Path(line).parts


@pytest.mark.depsfree
@pytest.mark.parametrize("root, reason", [
    ("native/engine/compat_ros", "names compat_ros"),
    ("native/engine/compat_ros/rclpy", "names compat_ros"),
    ("native/../native/engine", "not a repository-relative path"),
    ("/native/engine", "not a repository-relative path"),
    ("native\\engine", "not a repository-relative path"),
    (" native/engine", "not a repository-relative path"),
    ("native/host", "is no directory"),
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
                             "rclpy", "compat_ros"], capture_output=True, text=True, timeout=CHILD_TIMEOUT_S,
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
    assert result.stdout.splitlines() == [os.path.join(str(REPO), "native", name) for name in ("engine", "capture")]
    refused = subprocess.run([sys.executable, "-I", str(WRITER), "--pth-lines", str(REPO / "native")],
                             capture_output=True, text=True, timeout=CHILD_TIMEOUT_S)
    assert refused.returncode == 1 and refused.stdout == ""
    assert refused.stderr.startswith("import_roots: refused: ")
