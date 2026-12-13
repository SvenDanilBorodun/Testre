# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Can THIS account use the interpreter it runs on? (spec C, C4-01)

``run_proof_as_standard_user.ps1``'s launcher runs this first, as the standard user, with exactly
the interpreter and flags of the command after it (``-I -X utf8``: the same ``sys.path``, which the
stage's ``python313._pth`` decides). It walks every directory and opens every file on ``sys.path``,
and for ``--module NAME`` (the command's ``-m NAME``) says where NAME resolves, without importing
anything. A package directory this account may see but not read looks to the import system like an
empty namespace package: run 49098577330 ended in ``No module named pytest.__main__; 'pytest' is a
package and cannot be directly executed`` because ``pip --target`` had moved every package out of a
private temporary directory with that directory's ACL (``stage_base.ps1`` now resets each site).

    python -I -X utf8 probe_stage.py [--module NAME]

Exit 0: every file readable and NAME runnable; 1 otherwise (the report names the first
``MAX_LISTED`` paths). Standard library only, so it runs where pytest itself cannot be read.
"""

from __future__ import annotations

import argparse
import os
import platform
import sys
from importlib.machinery import PathFinder

PREFIX = "[stage-probe] "
MAX_LISTED = 20


def _say(out, text: str) -> None:
    print(PREFIX + text, file=out, flush=True)


def unreadable_paths(paths: list[str], out) -> list[tuple[str, str]]:
    """Every directory this account cannot list and every file it cannot open, under ``paths``."""
    problems: list[tuple[str, str]] = []

    def note(path: str, exc: OSError) -> None:
        problems.append((path, exc.strerror or type(exc).__name__))

    for index, entry in enumerate(paths):
        if os.path.isfile(entry):
            try:
                with open(entry, "rb"):
                    pass
            except OSError as exc:
                note(entry, exc)
            _say(out, f"sys.path[{index}] {entry}: a file")
            continue
        if not os.path.isdir(entry):
            # Nothing there can be imported, so nothing there can hide a module.
            _say(out, f"sys.path[{index}] {entry}: not there")
            continue
        files = 0
        for root, _dirs, names in os.walk(entry, onerror=lambda exc: note(exc.filename, exc)):
            for name in names:
                path = os.path.join(root, name)
                files += 1
                try:
                    with open(path, "rb"):
                        pass
                except OSError as exc:
                    note(path, exc)
        _say(out, f"sys.path[{index}] {entry}: {files} files")
    return problems


def module_problem(name: str, paths: list[str], out) -> str | None:
    """Why ``-m NAME`` cannot run from ``paths``, or None. Imports nothing: each component is looked
    up with the path finder in its parent's locations, as the import system would."""
    parts, where = name.split("."), paths
    for depth in range(1, len(parts) + 1):
        fullname = ".".join(parts[:depth])
        spec = PathFinder.find_spec(fullname, where)
        if spec is None:
            return f"{fullname} is not on sys.path"
        if spec.submodule_search_locations is None:
            if fullname != name:
                return f"{fullname} is a module, not a package: {spec.origin}"
            _say(out, f"-m {name}: the module {spec.origin}")
            return None
        if spec.origin is None or spec.loader is None or not spec.has_location:
            return (f"{fullname} is found only as a namespace package at "
                    f"{list(spec.submodule_search_locations)}: that directory exists but this account "
                    f"cannot read it, or it holds no __init__.py")
        where = list(spec.submodule_search_locations)
    _say(out, f"-m {name}: the package {spec.origin}")
    main = PathFinder.find_spec(name + ".__main__", where)
    if main is None:
        return f"{name} has no __main__ this account can read in {where}"
    _say(out, f"-m {name}: runs {main.origin}")
    return None


def probe(paths: list[str], module: str | None, out=sys.stdout) -> int:
    _say(out, f"interpreter {sys.executable} {platform.python_version()} isolated={sys.flags.isolated}; "
              f"account {os.environ.get('USERNAME') or os.environ.get('USER') or '?'}")
    failures = []
    problems = unreadable_paths(paths, out)
    if problems:
        failures.append(f"{len(problems)} path{'' if len(problems) == 1 else 's'} on sys.path this account cannot read")
        for path, why in problems[:MAX_LISTED]:
            _say(out, f"  cannot read {path} ({why})")
        if len(problems) > MAX_LISTED:
            _say(out, f"  ... and {len(problems) - MAX_LISTED} more")
    if module:
        why = module_problem(module, paths, out)
        if why:
            failures.append(why)
    for failure in failures:
        _say(out, "FAILED: " + failure)
    if not failures:
        _say(out, "every file on sys.path is readable" + (f" and -m {module} can run" if module else ""))
    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--module", help="the command's -m NAME: where it resolves, without importing it")
    args = parser.parse_args(argv)
    return probe(list(sys.path), args.module)


if __name__ == "__main__":
    sys.exit(main())
