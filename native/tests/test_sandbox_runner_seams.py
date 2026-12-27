# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The runner of today's container, read by the sandbox's broker on Windows (spec C, C6-03).

``robotis_ai_setup/docker/code_runner/runner/`` was written for Linux and stays the container's until C7-06. The broker
imports its supervisor, and the student process runs its launcher, unchanged. So nothing Windows lacks may be touched
while they load, and what is left must sit in the functions the broker replaces.

Which names Windows lacks is not remembered here: ``test_the_list_of_missing_names_is_windows_own`` asks the Windows leg's
own interpreter.
"""

from __future__ import annotations

import ast
import importlib.util
import json
import ntpath
import os
from pathlib import Path
import posixpath
import subprocess
import sys
import types

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "native" / "engine"))
import edubotics_sources  # noqa: E402

RUNNER = Path(edubotics_sources.abspath(edubotics_sources.CODE_RUNNER))
CHILD_TIMEOUT_S = 120
# Where the runner uses something Windows has no word for: (file, function) -> the names. Every function here is one the
# broker replaces or never calls; selftest.py is the image's own.
MISSING_ON_WINDOWS = {
    ("runner_limits.py", "apply_rlimits"): {"resource"},
    ("supervisor.py", "sweep_student_uid"): {"signal.SIGKILL"},
    ("supervisor.py", "kill_sequence"): {"os.killpg", "signal.SIGKILL"},
    ("supervisor.py", "bind"): {"socket.AF_UNIX"},
    ("supervisor.py", "main"): {"os.getuid"},
    ("lib/robot.py", "_open"): {"socket.AF_UNIX"},
}
OWN_MODULES = {"runner_limits", "supervisor", "edubotics_debug", "robot"}


def _above(module: str) -> list:
    parts = module.split(".")
    return [".".join(parts[:count]) for count in range(1, len(parts))]


@pytest.mark.depsfree
def test_the_names_a_file_uses_are_taken_as_it_imports_them():
    text = ("import importlib.util, os, xml.dom.minidom as dom\nfrom typing import Callable\n"
            "def f():\n    import resource\n    importlib.util.find_spec(os.path.join(resource.RLIMIT_AS))\n"
            "importlib.reload(dom.parse)\n")
    assert set(_module_uses(ast.parse(text))) == {
        ("<module>", "importlib.util", None), ("<module>", "os", None), ("<module>", "xml.dom.minidom", None),
        ("<module>", "typing", "Callable"), ("f", "resource", None), ("f", "importlib.util", "find_spec"), ("f", "os", "path"),
        ("f", "resource", "RLIMIT_AS"), ("<module>", "importlib", "reload"), ("<module>", "xml.dom.minidom", "parse")}


def _module_uses(tree: ast.AST):
    """``(function, module, attribute or None)`` of every standard-library name a file uses. A module is taken by the whole
    name it is imported by: ``import importlib.util`` is what puts ``util`` there, and before it ``importlib`` has none."""
    imported, owner = {}, {}
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for inner in ast.walk(node):
                owner[id(inner)] = node.name                 # breadth first: the innermost function is written last
    for node in ast.walk(tree):
        where = owner.get(id(node), "<module>")
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported[alias.asname or alias.name] = alias.name
                if alias.asname is None:                     # it brings the packages above it along
                    imported.update({above: above for above in _above(alias.name)})
                yield where, alias.name, None
        elif isinstance(node, ast.ImportFrom):
            for alias in node.names:
                yield where, node.module, alias.name
    for use in ast.walk(tree):
        if isinstance(use, ast.Attribute) and ast.unparse(use) not in imported and (
                module := imported.get(ast.unparse(use.value))):
            yield owner.get(id(use), "<module>"), module, use.attr


def _runner_uses():
    for path in sorted(RUNNER.rglob("*.py")):
        rel = path.relative_to(RUNNER).as_posix()
        if rel != "selftest.py":
            for function, module, attribute in _module_uses(ast.parse(path.read_text(encoding="utf-8"))):
                if module not in OWN_MODULES:
                    yield rel, function, module, attribute


@pytest.mark.depsfree
def test_what_windows_lacks_is_in_the_functions_the_broker_replaces():
    missing = {name for names in MISSING_ON_WINDOWS.values() for name in names}
    found: dict = {}
    for rel, function, module, attribute in _runner_uses():
        for name in (module, f"{module}.{attribute}"):
            if name in missing:
                found.setdefault((rel, function), set()).add(name)
    assert found == MISSING_ON_WINDOWS


@pytest.mark.depsfree
def test_the_list_of_missing_names_is_windows_own():
    """Asked on every platform, and only Windows lacks any: the runner's home is Linux. In an interpreter of its own, since in
    this one another test may have put a module there that Windows has not. A folder of the server package is called
    ``resource``, and Python takes any folder on its path for a package; it is none."""
    uses = sorted({(module, attribute or "") for _rel, _function, module, attribute in _runner_uses()})
    code = """
import importlib, json, sys
lacking = set()
for module, attribute in json.loads(sys.argv[1]):
    try:
        loaded = importlib.import_module(module)
        if loaded.__spec__.origin is None:
            raise ImportError("a folder")
    except ImportError:
        lacking.add(module)
    else:
        if attribute and not hasattr(loaded, attribute):
            lacking.add(module + "." + attribute)
print(json.dumps(sorted(lacking)))
"""
    done = subprocess.run([sys.executable, "-I", "-c", code, json.dumps(uses)], capture_output=True, text=True,
                          timeout=CHILD_TIMEOUT_S)
    lacking = {name for names in MISSING_ON_WINDOWS.values() for name in names} if sys.platform == "win32" else set()
    assert set(json.loads(done.stdout)) == lacking, done.stderr


@pytest.mark.depsfree
def test_the_runner_loads_and_its_limits_do_nothing_on_windows():
    """A process with the names Windows lacks taken away, before anything of the runner is loaded."""
    code = """
import os, signal, socket, sys
sys.modules["resource"] = None                       # an import of it raises ImportError, as on Windows
sys.platform = "win32"
for module, name in ((os, "killpg"), (os, "getuid"), (signal, "SIGKILL"), (socket, "AF_UNIX")):
    if hasattr(module, name):
        delattr(module, name)
sys.path.insert(0, sys.argv[1])
import runner_limits, supervisor
runner_limits.apply_rlimits("python")
runner_limits.apply_rlimits("java")
print(supervisor.KILLED_CODE)
"""
    done = subprocess.run([sys.executable, "-I", "-c", code, str(RUNNER)], capture_output=True, text=True,
                          timeout=CHILD_TIMEOUT_S)
    assert done.returncode == 0 and done.stdout.split() == ["-9"], done.stderr


def _load(name: str, *parts: str) -> types.ModuleType:
    if str(RUNNER) not in sys.path:
        sys.path.insert(0, str(RUNNER))
    spec = importlib.util.spec_from_file_location(name, RUNNER.joinpath(*parts))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.depsfree
def test_a_killed_program_reads_as_before():
    assert json.dumps({"code": _load("supervisor_under_test", "supervisor.py").KILLED_CODE}) == '{"code": -9}'


@pytest.mark.depsfree
@pytest.mark.parametrize("text, file", [
    ("pkg\\Helfer.java:7: error: ';' expected\n", "pkg/Helfer.java"),
    ("pkg/Helfer.java:7: error: ';' expected\n", "pkg/Helfer.java"),
    ("Main.java:7: error: ';' expected\r\n", "Main.java"),
    ("Main.java:7: Fehler: ';' expected\r\n", "Main.java"),
])
def test_a_compile_error_names_the_file_as_the_project_does(text, file):
    report = _load("supervisor_under_test", "supervisor.py").parse_javac_output(text)
    assert report == {"file": file, "line": 7, "text": "';' expected"}


@pytest.mark.depsfree
def test_a_compile_error_has_no_rest_of_windows_line_ends():
    """The report of a JDK for Windows (run 51416650373): every line ends in CR LF, and the student read both."""
    supervisor = _load("supervisor_under_test", "supervisor.py")
    report = ("Main.java:3: Fehler: Symbol nicht gefunden\n    fehlt();\n    ^\n  Symbol: Methode fehlt()\n"
              "  Ort: Klasse Main\n1 Fehler\n")
    for text in (report, report.replace("\n", "\r\n")):
        assert supervisor.parse_javac_output(text) == {
            "file": "Main.java", "line": 3, "text": "Symbol nicht gefunden — Symbol: Methode fehlt()"}


WINDOWS_ROOT = "C:\\Users\\Jörg Müller\\AppData\\Local\\Packages\\x\\AC\\1f2e"


@pytest.mark.depsfree
@pytest.mark.parametrize("separators, root, path, expected", [
    (ntpath, WINDOWS_ROOT, WINDOWS_ROOT + "\\main.py", "main.py"),
    (ntpath, WINDOWS_ROOT, WINDOWS_ROOT + "\\pkg\\helfer.py", "pkg/helfer.py"),
    (ntpath, WINDOWS_ROOT + "\\", WINDOWS_ROOT + "\\main.py", "main.py"),
    (ntpath, WINDOWS_ROOT, WINDOWS_ROOT.upper().replace("\\", "/") + "/Pkg/Helfer.py", "Pkg/Helfer.py"),
    (ntpath, WINDOWS_ROOT, WINDOWS_ROOT + "2\\main.py", None),
    (ntpath, WINDOWS_ROOT, "C:\\app\\sandbox\\runner\\lib\\robot.py", None),
    (ntpath, WINDOWS_ROOT, "main.py", None),
    (posixpath, "/work/r-1", "/work/r-1/main.py", "main.py"),
    (posixpath, "/work/r-1", "/work/r-1/pkg/helfer.py", "pkg/helfer.py"),
    (posixpath, "/work/r-1/", "/work/r-1/main.py", "main.py"),
    (posixpath, "/work/r-1", "/work/R-1/main.py", None),
    (posixpath, "/work/r-1", "/work/r-12/main.py", None),
    (posixpath, "/work/r-1", "main.py", None),
])
def test_a_project_file_is_known_by_its_path_on_both_platforms(monkeypatch, separators, root, path, expected):
    """What breakpoints, the marked line and the last values are named by. On Linux nothing changes: a relative
    ``co_filename`` (a program's own ``compile``) stays nobody's."""
    debug = _load("edubotics_debug_under_test", "lib", "edubotics_debug.py")
    monkeypatch.setattr(debug, "os", types.SimpleNamespace(path=separators, sep=separators.sep))
    assert debug.project_relpath(path, root) == expected


@pytest.mark.depsfree
def test_only_an_exact_str_is_looked_at():
    class Hostile(str):
        def startswith(self, *_):
            raise AssertionError("a student's method ran")
    debug = _load("edubotics_debug_under_test", "lib", "edubotics_debug.py")
    assert debug.project_relpath(Hostile("/work/r-1/main.py"), "/work/r-1") is None


@pytest.mark.depsfree
@pytest.mark.skipif(sys.platform == "win32", reason="the Linux container's own starts, which Windows never takes")
def test_the_container_starts_what_it_started_before(monkeypatch):
    """Every command line, environment and option the container's programs start with, to the letter."""
    supervisor = _load("supervisor_under_test", "supervisor.py")
    started = []

    class Done:
        returncode = 0

        def communicate(self, timeout):
            assert timeout == 60.0
            return b"", None

    monkeypatch.setattr(supervisor, "spawn_as_student", lambda argv, **options: started.append((argv, options)) or Done())
    run = supervisor.Run(None, {"run_id": "w 1", "token": "0" * 32, "language": "java", "breakpoints": {},
                                "files": {"Main.java": "", "a/B.java": ""}}, "/run/edubotics/code")
    flags = supervisor.L.JAVA_FLAGS
    shim = ["/usr/bin/python3", "-I", "/opt/edubotics/runner/sandbox_exec.py", "java"]
    out = f"{run.run_dir}/out"
    student = {"CODE_RPC_SOCKET": "/run/edubotics/code/rpc.sock", "CODE_RUN_TOKEN": "0" * 32}
    pipe = subprocess.PIPE
    assert run._compile_java() is True
    run._spawn_java()
    run._spawn_python()
    read_end = started[2][1]["pass_fds"][0]
    os.close(run._bp_write_fd)
    assert started == [
        ([*shim, "/opt/java/openjdk/bin/javac",
          *(f"-J{flag}" for flag in (*flags, "-Duser.language=de", "-Dstdout.encoding=UTF-8", "-Dstderr.encoding=UTF-8")), "-g", "-encoding", "UTF-8", "-d", out,
          "-cp", "/opt/edubotics/runner/java-classes", "Main.java", "a/B.java"],
         {"env": {}, "cwd": run.run_dir, "stdout": pipe, "stderr": subprocess.STDOUT}),
        ([*shim, "/opt/java/openjdk/bin/java", *flags, "-cp", f"{out}:/opt/edubotics/runner/java-classes",
          "edubotics.Launcher", "Main", "Main.java", "a/B.java"],
         {"env": student, "cwd": run.run_dir, "stdout": pipe, "stderr": pipe}),
        (["/usr/bin/python3", "-I", "-u", "/opt/edubotics/runner/student_main.py", run.run_dir, str(read_end)],
         {"env": student, "cwd": run.run_dir, "stdout": pipe, "stderr": pipe, "pass_fds": (read_end,)})]


@pytest.mark.depsfree
def test_the_platforms_part_of_a_run_is_what_it_was(monkeypatch):
    supervisor = _load("supervisor_under_test", "supervisor.py")
    calls = []
    monkeypatch.setattr(supervisor, "run_helper", lambda *args: calls.append(args) or (0, ""))
    monkeypatch.setattr(supervisor, "spawn_as_student", lambda argv, **options: calls.append((argv, options)))
    monkeypatch.setattr(supervisor, "kill_sequence", lambda proc: calls.append(("kill", proc)))
    run = supervisor.Run(None, {"run_id": "w", "token": "0" * 32, "language": "python", "breakpoints": {},
                                "files": {"main.py": "ü"}}, "/ipc")
    run._stage()
    run._spawn(["x"], env={}, cwd="/")
    run._kill(None)
    run._remove()
    assert calls == [("stage", run.run_dir, '{"files":{"main.py":"ü"}}'.encode()), (["x"], {"env": {}, "cwd": "/"}),
                     ("kill", None), ("remove", run.run_dir)]
