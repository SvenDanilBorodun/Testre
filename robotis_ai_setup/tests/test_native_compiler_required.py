# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A lost C compiler never turns the firmware's checks into silent skips in CI (review CI-20).

Every native test that needs the C compiler asks ONE helper, ``hostbuild.need_compiler(test)``: without a
compiler it skips the test with its reason on a workstation and FAILS it under GitHub Actions and on the native
proof's legs (whose standard user on Windows does not see GITHUB_ACTIONS). No other
module decides that by itself (AST fence: no ``compiler()`` in a condition, an assertion or a skip, no
"no C compiler" sentence of its own). Proven on real test modules in a child process with ``CC`` pointing
nowhere: under ``GITHUB_ACTIONS`` they fail, without it they skip.
"""

from __future__ import annotations

import ast
import glob
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

_TESTS = os.path.dirname(os.path.abspath(__file__))
_REPO = os.path.abspath(os.path.join(_TESTS, "..", ".."))
_HOST = os.path.join(_REPO, "native", "firmware", "host")
if _HOST not in sys.path:
    sys.path.insert(0, _HOST)

import hostbuild  # noqa: E402

SKIP_DIRS = {"build", "__pycache__", "node_modules"}
_DECIDING = (ast.Compare, ast.BoolOp, ast.UnaryOp, ast.If, ast.IfExp, ast.While, ast.Assert)
# One module of each way a native test reaches the compiler: a soft-board case, the core harness, a codec run.
PROOF_MODULES = ("test_native_armlink_board_versions.py", "test_native_core_boot.py",
                 "test_native_protocol_robustness.py")


def _modules():
    for dirpath, dirnames, filenames in os.walk(os.path.join(_REPO, "native")):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for name in filenames:
            if name.endswith(".py"):
                yield os.path.join(dirpath, name)
    yield from glob.glob(os.path.join(_TESTS, "test_native_*.py"))


def _is_compiler_call(node):
    if not isinstance(node, ast.Call):
        return False
    func = node.func
    return (isinstance(func, ast.Attribute) and func.attr == "compiler") or (
        isinstance(func, ast.Name) and func.id == "compiler")


def _is_skip_call(node):
    if not isinstance(node, ast.Call):
        return False
    func = node.func
    name = func.attr if isinstance(func, ast.Attribute) else func.id if isinstance(func, ast.Name) else ""
    return name in ("skipTest", "skipIf", "skipUnless", "SkipTest")


def offenders_in(sources):
    """Every place in ``sources`` (``(where, text)`` pairs) that decides by itself what a missing compiler
    means."""
    found = []
    for where, text in sources:
        tree = ast.parse(text, filename=where)
        parents = {}
        for node in ast.walk(tree):
            for child in ast.iter_child_nodes(node):
                parents[child] = node
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and "no C compiler" in node.value:
                found.append(f"{where}:{node.lineno}: its own 'no C compiler' sentence")
            if isinstance(node, ast.FunctionDef) and node.name.strip("_") in ("need_cc", "need_compiler"):
                found.append(f"{where}:{node.lineno}: a compiler helper of its own ({node.name})")
            if not _is_compiler_call(node):
                continue
            up = parents.get(node)
            while up is not None:
                if isinstance(up, _DECIDING) or _is_skip_call(up):
                    found.append(f"{where}:{node.lineno}: decides on compiler() itself")
                    break
                if isinstance(up, ast.stmt):
                    break
                up = parents.get(up)
    return found


def offenders():
    """``offenders_in`` over every native module and native test except ``hostbuild.py`` and this fence (its
    cases spell what it looks for); and how many."""
    own = {os.path.abspath(hostbuild.__file__), os.path.abspath(__file__)}
    sources = []
    for path in _modules():
        if os.path.abspath(path) not in own:
            with open(path, encoding="utf-8") as fh:
                sources.append((os.path.relpath(path, _REPO), fh.read()))
    return offenders_in(sources), len(sources)


class OneHelper(unittest.TestCase):
    def test_no_module_decides_about_a_missing_compiler_by_itself(self):
        found, scanned = offenders()
        self.assertGreater(scanned, 50)
        self.assertEqual(found, [], "use hostbuild.need_compiler(test): it fails under GitHub Actions")

    def test_the_fence_sees_each_way_of_deciding(self):
        cases = {
            "if hostbuild.compiler() is None:\n    self.skipTest('x')\n": 1,
            "@unittest.skipUnless(hostbuild.compiler(), 'x')\ndef t(): pass\n": 1,
            "if not compiler():\n    pass\n": 1,
            "def _need_cc(t):\n    pass\n": 1,
            "s = 'no C compiler here'\n": 1,
            "cmd = [hostbuild.compiler(), '-O1']\n": 0,
        }
        for text, want in cases.items():
            with self.subTest(text=text):
                self.assertEqual(len(offenders_in([("case", text)])), want)

    def test_the_helper_skips_on_a_workstation_and_fails_where_everything_must_run(self):
        probe = unittest.TestCase()

        def said(*names):
            """What it does without a compiler where these variables stand, and its sentence."""
            clean = {k: v for k, v in os.environ.items() if k not in ("GITHUB_ACTIONS", "EDUBOTICS_NATIVE_STACK")}
            with mock.patch.dict(os.environ, {**clean, "CC": "nowhere-cc", **dict(names)}, clear=True):
                try:
                    hostbuild.need_compiler(probe, "the C codec")
                except unittest.SkipTest as skipped:
                    return "skip", str(skipped)
                except probe.failureException as failed:
                    return "fail", str(failed)
            return "goes on", ""

        with mock.patch.object(hostbuild, "compiler", return_value=None):
            for names, want in (((), "skip"), ((("EDUBOTICS_NATIVE_STACK", "0"),), "skip"),
                                ((("GITHUB_ACTIONS", "true"),), "fail"), ((("EDUBOTICS_NATIVE_STACK", "1"),), "fail")):
                with self.subTest(names=names):
                    verdict, sentence = said(*names)
                    self.assertEqual(verdict, want)
                    self.assertIn("nowhere-cc", sentence)
                    self.assertIn("the C codec", sentence)
        with mock.patch.object(hostbuild, "compiler", return_value="/usr/bin/cc"):
            self.assertEqual(said(("GITHUB_ACTIONS", "true")), ("goes on", ""))


class RealModulesWithoutACompiler(unittest.TestCase):
    def _run(self, module, github):
        env = {k: v for k, v in os.environ.items() if k not in ("GITHUB_ACTIONS", "EDUBOTICS_NATIVE_STACK")}
        env["CC"] = os.path.join(_REPO, "no-such-dir", "cc")
        if github:
            env["GITHUB_ACTIONS"] = "true"
        done = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", _TESTS, "-p", module],
                              capture_output=True, text=True, timeout=600, env=env, cwd=os.path.dirname(_TESTS))
        return done.returncode, done.stderr.strip().splitlines()[-1] if done.stderr.strip() else ""

    def test_they_fail_under_github_actions_and_skip_elsewhere(self):
        for module in PROOF_MODULES:
            with self.subTest(module=module):
                code, summary = self._run(module, github=True)
                self.assertNotEqual(code, 0, summary)
                self.assertTrue(summary.startswith("FAILED (failures="), summary)
                self.assertNotIn("skipped", summary)
                code, summary = self._run(module, github=False)
                self.assertEqual(code, 0, summary)
                self.assertTrue(summary.startswith("OK (skipped="), summary)


class SharedBuilds(unittest.TestCase):
    def test_the_processes_of_a_run_share_the_core_as_it_is_and_never_a_copy_of_it(self):
        hostbuild.need_compiler(self)
        ask = (f"import sys; sys.path.insert(0, {os.path.dirname(hostbuild.__file__)!r}); import hostbuild as h; "
               "same = ('kernel.h', '#define BP_KERNEL_H', '#define BP_KERNEL_H'); "
               "print(h.build_kernel_lib()); print(h.build_kernel_lib(core=h.core_with([same])))")
        with tempfile.TemporaryDirectory() as folder:
            env = {**os.environ, hostbuild.SHARED_ENV: folder}
            runs = [subprocess.run([sys.executable, "-c", ask], capture_output=True, text=True, timeout=300, env=env,
                                   check=True).stdout.split() for _ in range(2)]
            self.assertEqual(runs[0][0], runs[1][0])
            self.assertEqual(os.listdir(folder), [os.path.basename(runs[0][0])], "one build, and no half one beside it")
        self.assertNotEqual(runs[0][1], runs[1][1])
        env.pop(hostbuild.SHARED_ENV)
        alone = subprocess.run([sys.executable, "-c", ask], capture_output=True, text=True, timeout=300, env=env, check=True)
        self.assertFalse(alone.stdout.startswith(folder))

    def test_a_build_that_another_process_finished_first_and_holds_open_is_taken(self):
        """Two processes began the same build; the other one was faster and has its library loaded: Windows lets nobody
        put another file in the place of a loaded one."""
        hostbuild.need_compiler(self)
        begin = f"import ctypes, subprocess, sys; sys.path.insert(0, {os.path.dirname(hostbuild.__file__)!r}); import hostbuild as h; "
        faster = begin + "ctypes.CDLL(h.build_kernel_lib()); print('loaded', flush=True); sys.stdin.read()"
        slower = begin + f"""
run = subprocess.run
def and_then_the_other(*args, **kw):
    done = run(*args, **kw)
    h.subprocess.run = run
    global other
    other = subprocess.Popen([sys.executable, "-c", {faster!r}], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    assert other.stdout.readline() == "loaded\\n"
    return done
h.subprocess.run = and_then_the_other
library = h.build_kernel_lib()
ctypes.CDLL(library).bp_sb_new
other.communicate()
print(library)"""
        with tempfile.TemporaryDirectory() as folder:
            done = subprocess.run([sys.executable, "-c", slower], capture_output=True, text=True, timeout=600,
                                  env={**os.environ, hostbuild.SHARED_ENV: folder})
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual(os.listdir(folder), [os.path.basename(done.stdout.strip())], "one build, and no half one beside it")


if __name__ == "__main__":
    unittest.main()
