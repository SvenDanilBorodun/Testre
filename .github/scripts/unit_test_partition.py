#!/usr/bin/env python3
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Run one part of robotis_ai_setup/tests: ci.yml's python-tests or native-tests.

    cd robotis_ai_setup
    python ../.github/scripts/unit_test_partition.py main     # python-tests' „Unit tests"
    python ../.github/scripts/unit_test_partition.py native   # native-tests

The deps-free suite is one directory, run before as ``python -m unittest
discover -s tests -v``. Round 1 of the native app added the ``test_native_*``
modules (C compiles, the soft board), which took the python-tests job past its
45-minute limit, so they run in a job of their own (owner decision 2026-12-11).

The split is ONE predicate over the module's file name, so every module is in
exactly one part: the modules ``discover`` would load (``test*.py`` directly in
``tests/``, an identifier name) whose name starts with ``test_native_`` are
``native``, every other one is ``main``. tests/test_ci_unit_test_partition.py
holds ci.yml to exactly these two calls and the union of the parts to every
module.

Each part runs as discover runs the whole: the tests directory first on
``sys.path``, then the working directory; one module that cannot be imported
is one failing test that names it, one that raises ``SkipTest`` at import one
skipped test; ``-v``'s output. ``main`` without a module fails (a renamed
directory), ``native`` without one passes with a notice (a branch from before
the native app, release/2.41, has none); a part whose modules run no test
fails, like ``unittest`` since Python 3.12.
"""

from __future__ import annotations

import argparse
import fnmatch
import os
import re
import sys
import traceback
import unittest

DISCOVER_PATTERN = "test*.py"  # unittest discover's default
NATIVE_PREFIX = "test_native_"
PARTS = ("main", "native")
# unittest.loader's VALID_MODULE_NAME: discover loads only such a file.
_VALID_MODULE_NAME = re.compile(r"[_a-z]\w*\.py$", re.IGNORECASE)


def all_modules(tests_dir: str) -> list[str]:
    """Every module ``discover -s tests`` loads: the files directly in it."""
    return sorted(name[:-3] for name in os.listdir(tests_dir)
                  if os.path.isfile(os.path.join(tests_dir, name))
                  and fnmatch.fnmatch(name, DISCOVER_PATTERN) and _VALID_MODULE_NAME.match(name))


def part_of(module: str) -> str:
    return "native" if module.startswith(NATIVE_PREFIX) else "main"


def modules(tests_dir: str, part: str) -> list[str]:
    if part not in PARTS:
        raise ValueError(f"unknown part {part!r}; the parts are {PARTS}")
    return [m for m in all_modules(tests_dir) if part_of(m) == part]


def _failed_import(module: str, message: str) -> unittest.TestCase:
    class ModuleImportFailure(unittest.TestCase):
        def runTest(self):
            raise ImportError(message)
    ModuleImportFailure.__qualname__ = ModuleImportFailure.__name__ = module
    return ModuleImportFailure()


def _skipped_module(module: str, reason: str) -> unittest.TestCase:
    class ModuleSkipped(unittest.TestCase):
        def runTest(self):
            self.skipTest(reason)
    ModuleSkipped.__qualname__ = ModuleSkipped.__name__ = module
    return ModuleSkipped()


def suite(names: list[str]) -> unittest.TestSuite:
    loader = unittest.TestLoader()
    out = unittest.TestSuite()
    for name in names:
        try:
            out.addTests(loader.loadTestsFromName(name))
        except unittest.SkipTest as exc:
            out.addTest(_skipped_module(name, str(exc)))
        except Exception:  # noqa: BLE001 - discover turns any import failure into a failing test
            out.addTest(_failed_import(name, f"Failed to import test module: {name}\n{traceback.format_exc()}"))
    return out


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("part", choices=PARTS)
    parser.add_argument("--tests-dir", default="tests")
    args = parser.parse_args(argv)
    tests_dir = os.path.abspath(args.tests_dir)
    names = modules(tests_dir, args.part)
    if not names:
        if args.part == "native":
            print(f"No {NATIVE_PREFIX}* module in {args.tests_dir}: nothing to run (a branch from before "
                  "the native app).")
            return 0
        print(f"::error::no test module in {args.tests_dir}: renamed or moved?", file=sys.stderr)
        return 1
    # As `python -m unittest discover -s tests` sets it up: the tests directory first, then
    # the working directory (here the script's own directory would stand in its place).
    sys.path[0:1] = [tests_dir, os.getcwd()]
    print(f"{args.part}: {len(names)} modules", flush=True)
    result = unittest.TextTestRunner(verbosity=2).run(suite(names))
    if result.testsRun == 0:
        print(f"::error::the {args.part} part ran no test", file=sys.stderr)
        return 5
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())
