# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The shim never reaches anything but the robot tier (spec C, C4-04; Appendix 1 A1 rule 1).

``native/engine/compat_ros`` serves the ROS import names (``rclpy`` and the message packages); on a ROS image it
would shadow the real rclpy. Only ``edubotics_robot.bootstrap.install()`` (C4-05) puts it on ``sys.path``: no
``.pth`` names it, no workflow sets a PYTHONPATH with it, no ``conftest.py`` sits at the repository root, no module
of ``native/engine`` but ``bootstrap.py`` names it in code, and no function of ``native/engine`` but
``bootstrap.install`` changes ``sys.path`` at all. A fresh interpreter with only the server package on its path
cannot import ``rclpy``. And neither ``build-images.sh``'s staging nor ``image_source_parity.sh`` names ``native/``,
so the shim never reaches a ROS image (both files are only READ here).
"""

from __future__ import annotations

import ast
import json
import os
from pathlib import Path
import re
import subprocess
import sys

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "native" / "protocol"))
import reference_paths  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import ast_fence  # noqa: E402

ENGINE = REPO / "native" / "engine"
BOOTSTRAP = ENGINE / "edubotics_robot" / "bootstrap.py"
BUILD_IMAGES = REPO / "robotis_ai_setup" / "docker" / "build-images.sh"
IMAGE_PARITY = REPO / ".github" / "scripts" / "image_source_parity.sh"
CHILD_TIMEOUT_S = 120   # an interpreter start measured 0.05 s on a workstation


SKIP_DIRS = {".git", ".claude", "node_modules", "__pycache__"}


def _files(suffixes: tuple) -> list[Path]:
    """The repository's files with one of ``suffixes``, read from the checkout (no git: the Windows leg's
    standard user does not own the checkout, and git refuses such a repository)."""
    found = []
    for directory, subdirectories, names in os.walk(REPO):
        subdirectories[:] = [d for d in subdirectories if d not in SKIP_DIRS and not d.startswith(".venv")]
        found += [Path(directory) / name for name in names if name.endswith(suffixes)]
    return found


@pytest.mark.depsfree
def test_a_fresh_interpreter_with_the_server_package_cannot_import_rclpy():
    """Never ``rclpy`` or a message package; the engine's own packages exactly when the interpreter's own path
    files carry the import roots (``import_roots.ROOTS``: the staged base's ``python313._pth``, a
    ``make_dev_venv.sh`` venv's ``.pth``), as they do on the Windows leg and do not in the Linux leg's venv."""
    server = reference_paths.abspath(reference_paths.SERVER_PACKAGE_PARENT)
    child = ("import importlib.util, json, os, sys\n"
             "roots = any(os.path.normcase(os.path.abspath(p)) == os.path.normcase(sys.argv[2]) for p in sys.path)\n"
             "sys.path.insert(0, sys.argv[1])\n"
             "found = {name: importlib.util.find_spec(name) is not None for name in sys.argv[3:]}\n"
             "print(json.dumps({'roots': roots, 'found': found}))\n")
    names = ["rclpy", "std_msgs", "edubotics_runtime", "physical_ai_server"]
    result = subprocess.run([sys.executable, "-I", "-c", child, server, str(ENGINE), *names], capture_output=True,
                            text=True, timeout=CHILD_TIMEOUT_S)
    assert result.returncode == 0, result.stderr
    report = json.loads(result.stdout)
    assert report["found"] == {"rclpy": False, "std_msgs": False, "edubotics_runtime": report["roots"],
                               "physical_ai_server": True}, report


@pytest.mark.depsfree
def test_nothing_but_the_bootstrap_puts_the_shim_on_the_path():
    assert not (REPO / "conftest.py").exists(), "a conftest.py at the repository root"
    for path in _files((".pth",)):
        assert "compat_ros" not in path.read_text(encoding="utf-8"), path
    workflows = [p for p in (REPO / ".github").rglob("*") if p.suffix in (".yml", ".yaml")]
    assert workflows
    for path in workflows:
        for line in path.read_text(encoding="utf-8").splitlines():
            assert not ("PYTHONPATH" in line and "native" in line), f"{path.name}: {line.strip()}"
    for path in sorted(ENGINE.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and "compat_ros" in node.value:
                docstrings = {id(n.body[0].value) for n in ast.walk(tree)
                              if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef)) and n.body
                              and isinstance(n.body[0], ast.Expr)}
                assert id(node) in docstrings or path == BOOTSTRAP, \
                    f"{path.relative_to(REPO)}:{node.lineno} names compat_ros in code"
        uses = path_state_uses(tree)
        if path == BOOTSTRAP:
            install = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "install"]
            inside = {id(n) for n in ast.walk(install[0])} if install else set()
            assert uses and all(id(node) in inside for node in uses), \
                "bootstrap.py uses the import path outside install(), or not at all"
        elif path == LOADS_BY_NAME:
            assert {type(node) for node in uses} == {ast.Call}, "it imports by name, and touches nothing else of these"
        else:
            assert not uses, \
                f"{path.relative_to(REPO)}:{uses[0].lineno} uses the import path (only bootstrap.install may)"


# Where an import is looked for (A1 rule 1's fence, fail closed): ANY use of these outside bootstrap.install, read
# or written, an item, a method or the object handed on. No module of native/engine reads them anywhere else, so no
# read-only use is allowed; one that a later package needs joins here with its reason.
PATH_STATE = ("sys.path", "sys.meta_path", "sys.path_hooks", "sys.path_importer_cache", "sys.__dict__", "site")
PATH_MODULES = ("sys", "site")
# The app's self-test imports every compiled module of the package folders, by the names of their files (C7-01): a child of its own that ends then.
LOADS_BY_NAME = ENGINE / "edubotics_proc" / "loaded.py"


def _path_state(origin: str) -> bool:
    return any(origin == state or origin.startswith(state + ".") for state in PATH_STATE) or ".__path__" in origin


def path_state_uses(tree: ast.AST) -> list:
    """Every node that uses where imports are looked for, through any alias ``ast_fence.Names`` resolves: a load,
    store or ``del`` of ``PATH_STATE`` (also through ``getattr``, ``vars(sys)``, ``sys.__dict__``, an
    ``import_module``), a package's ``__path__``, ``sys`` itself handed on, ``vars``/``setattr``/``delattr`` on
    ``sys``, an augmented assignment through an alias, and every form the fence cannot resolve
    (``ast_fence.unresolvable``). Binding or unbinding a plain name is no use; the outermost part of a dotted
    name is judged, so ``sys.path.insert`` counts once."""
    names = ast_fence.Names(tree)
    parts = {id(node.value) for node in ast.walk(tree) if isinstance(node, ast.Attribute)}
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.AugAssign) and any(map(_path_state, names.origins(node.target))):
            found.append(node)
        elif isinstance(node, ast.Attribute) and node.attr == "__path__":
            found.append(node)
        elif isinstance(node, (ast.Name, ast.Attribute, ast.Subscript, ast.Call)) and id(node) not in parts \
                and not (isinstance(node, ast.Name) and not isinstance(node.ctx, ast.Load)):
            origins = names.origins(node)
            function = names.origins(node.func) if isinstance(node, ast.Call) else set()
            if any(map(_path_state, origins)) or "sys" in origins and isinstance(node, ast.Name) \
                    or function & {"vars", "setattr", "delattr"} and node.args \
                    and "sys" in names.origins(node.args[0]):
                found.append(node)
    return found + [node for node, _ in ast_fence.unresolvable(tree, names, PATH_MODULES)]


# Each way of using the import path, one per line; the uses are line 5 (binding an alias reads ``sys.path``) and
# lines 7-50 (line 50: a ``__path__`` whose package the source does not name); obtaining ``sys`` (line 6) is no
# use, nor are the last four.
PATH_FORMS = """\
import sys, site, importlib, functools, operator
import sys as s
from sys import path, meta_path as finders
from sys import path_hooks
alias = sys.path
module = importlib.import_module("sys")
sys.path.insert(0, 'a')
sys.path[:0] = ['b']
sys.path = []
sys.path += ['c']
del sys.path[0]
s.path.append('d')
path.insert(0, 'e')
alias.extend(['f'])
alias += ['g']
module.path.insert(0, 'h')
getattr(sys, "path").append('i')
vars(sys)["path"].insert(0, 'j')
sys.__dict__["path"].append('k')
importlib.import_module("sys").path.append('l')
__import__("sys").path.append('m')
sys.modules["sys"].path.append('n')
finders.insert(0, object())
path_hooks.append(len)
sys.path_importer_cache.clear()
sys.path_importer_cache['x'] = None
site.addsitedir('o')
setattr(sys, "path", [])
setattr(sys, attribute_name, [])
exec("sys.path.append('p')")
getattr(sys, attribute_name).append('q')
sys.modules[module_name].path.append('r')
importlib.import_module(module_name).path.append('s')
sys.path.index('a')
x = sys.path[:]
insert = sys.path.insert
pair, number = sys.path, 1
for one in [sys.path]: one.append('t')
(found := sys.path).append('u')
def defaulted(target=sys.path): target.append('v')
list.insert(sys.path, 0, 'w')
operator.setitem(sys.path, slice(0, 0), ['x'])
list(map(sys.path.append, ['y']))
functools.partial(sys.path.insert, 0)('z')
importlib.reload(site)
handed = sys
rclpy.__path__.append('aa')
d = vars(sys)
x = len(sys.path)
package().__path__.append('bb')
path = ['not', 'the', 'path']
sys.modules[module_name] = object()
x = sys.argv
sys.stderr.write('x')
"""
PATH_USE_LINES = [5, *range(7, 51)]


@pytest.mark.depsfree
def test_the_path_scan_sees_every_use_of_the_import_path():
    uses = sorted({node.lineno for node in path_state_uses(ast.parse(PATH_FORMS))})
    assert uses == PATH_USE_LINES, uses


@pytest.mark.depsfree
def test_no_engine_module_holds_a_form_the_path_scan_cannot_resolve():
    for path in sorted(ENGINE.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        found = ast_fence.unresolvable(tree, ast_fence.Names(tree), PATH_MODULES)
        allowed = 2 * ["importlib.import_module with a computed name"] if path == LOADS_BY_NAME else []
        assert [what for _, what in found] == allowed, f"{path.relative_to(REPO)}: {found}"


@pytest.mark.depsfree
def test_this_interpreters_path_files_never_name_the_shim():
    """The path files the interpreter running this suite read at its start - every ``.pth`` of its site
    directories (``make_dev_venv.sh``'s ``import_roots.PTH_NAME`` among them) and a ``._pth`` beside it (the
    staged base's ``python313._pth``) - name no ``compat_ros`` (A1 rule 1)."""
    import site
    import sysconfig

    directories = {*site.getsitepackages(), sysconfig.get_path("purelib"), sysconfig.get_path("platlib")}
    files = [p for d in directories if os.path.isdir(d) for p in Path(d).glob("*.pth")]
    files += list(Path(sys.executable).parent.glob("*._pth"))
    for path in files:
        assert "compat_ros" not in path.read_text(encoding="utf-8", errors="replace"), path


@pytest.mark.depsfree
def test_no_image_build_stages_native():
    for script in (BUILD_IMAGES, IMAGE_PARITY):
        text = script.read_text(encoding="utf-8")
        code = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))
        assert not re.search(r"(^|[\s/\"'$({])native/", code), f"{script.name} names native/"
        assert "compat_ros" not in text and "edubotics_runtime" not in text
    staged = re.findall(r'cp -a "\$\{PHYSICAL_AI_TOOLS_DIR\}/([^"]+)"', BUILD_IMAGES.read_text(encoding="utf-8"))
    assert staged == ["physical_ai_server/."], staged
    server = Path(reference_paths.abspath(reference_paths.SERVER_PACKAGE_PARENT))
    assert not any(p.name in ("compat_ros", "rclpy", "edubotics_runtime") for p in server.rglob("*") if p.is_dir())
