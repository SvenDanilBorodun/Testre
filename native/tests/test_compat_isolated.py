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
    server = reference_paths.abspath(reference_paths.SERVER_PACKAGE_PARENT)
    child = ("import importlib.util, json, sys\n"
             "sys.path.insert(0, sys.argv[1])\n"
             "print(json.dumps({name: importlib.util.find_spec(name) is not None for name in sys.argv[2:]}))\n")
    names = ["rclpy", "std_msgs", "edubotics_runtime", "physical_ai_server"]
    result = subprocess.run([sys.executable, "-I", "-c", child, server, *names], capture_output=True, text=True,
                            timeout=CHILD_TIMEOUT_S)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == '{"rclpy": false, "std_msgs": false, "edubotics_runtime": false, ' \
                                    '"physical_ai_server": true}'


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
        writes = sys_path_writes(tree)
        if path == BOOTSTRAP:
            install = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "install"]
            inside = {id(n) for n in ast.walk(install[0])} if install else set()
            assert writes and all(id(node) in inside for node in writes), \
                "bootstrap.py changes sys.path outside install(), or not at all"
        else:
            assert not writes, \
                f"{path.relative_to(REPO)}:{writes[0].lineno} changes sys.path (only bootstrap.install may)"


# What decides where an import is looked for, and the calls that write it (A1 rule 1's fence, fail closed).
PATH_STATE = frozenset({"sys.path", "sys.meta_path", "sys.path_hooks", "sys.path_importer_cache"})
PATH_MUTATORS = ("insert", "append", "extend", "remove", "pop", "clear", "reverse", "sort", "__setitem__",
                 "__delitem__", "__iadd__", "update", "setdefault", "popitem")
SITE_WRITERS = frozenset({"site.addsitedir", "site.addpackage", "site.addsitepackages", "site.addusersitepackages",
                          "site.main", "site.venv"})
PATH_MODULES = ("sys", "site")


def sys_path_writes(tree: ast.AST) -> list:
    """Every node that changes where imports are looked for, through any alias ``ast_fence.Names`` resolves: a
    mutating method call on ``sys.path``, ``sys.meta_path``, ``sys.path_hooks`` or ``sys.path_importer_cache``,
    an assignment, augmented assignment or ``del`` of one of them or of an item or slice of one, ``site``'s
    writers, ``setattr``/``delattr`` on ``sys``, and every form the fence cannot resolve
    (``ast_fence.unresolvable``). Binding a name to ``sys.path`` writes nothing; what is done through it does."""
    names = ast_fence.Names(tree)

    def state(node) -> bool:
        if names.origins(node) & PATH_STATE:
            return True
        return isinstance(node, ast.Subscript) and bool(names.origins(node.value) & PATH_STATE)

    def written(target) -> bool:            # a plain name is rebound, never written through
        return not isinstance(target, ast.Name) and state(target)
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            function = names.origins(node.func)
            if (isinstance(node.func, ast.Attribute) and node.func.attr in PATH_MUTATORS and state(node.func.value)) \
                    or function & SITE_WRITERS \
                    or (function & {"setattr", "delattr"} and node.args and "sys" in names.origins(node.args[0])):
                found.append(node)
        elif isinstance(node, ast.Assign) and any(written(target) for target in node.targets):
            found.append(node)
        elif isinstance(node, ast.AnnAssign) and written(node.target):
            found.append(node)
        elif isinstance(node, ast.AugAssign) and state(node.target):
            found.append(node)
        elif isinstance(node, ast.Delete) and any(written(target) for target in node.targets):
            found.append(node)
    return found + [node for node, _ in ast_fence.unresolvable(tree, names, PATH_MODULES)]


# Each way of changing the import path, one per line, after the setup lines; the expected line numbers.
PATH_FORMS = """\
import sys, site, importlib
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
path = ['not', 'the', 'path']
sys.modules[module_name] = object()
x = sys.modules[module_name]
"""
PATH_WRITE_LINES = [*range(7, 34), 38]


@pytest.mark.depsfree
def test_the_sys_path_scan_sees_every_way_to_change_it():
    writes = sorted({node.lineno for node in sys_path_writes(ast.parse(PATH_FORMS))})
    assert writes == PATH_WRITE_LINES, writes


@pytest.mark.depsfree
def test_no_engine_module_holds_a_form_the_path_scan_cannot_resolve():
    for path in sorted(ENGINE.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        found = ast_fence.unresolvable(tree, ast_fence.Names(tree), PATH_MODULES)
        assert not found, f"{path.relative_to(REPO)}: {found}"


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
