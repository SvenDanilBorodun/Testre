# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The native app's import roots (spec C, C4-05): the directories of this repository on an interpreter's
``sys.path``, so that ``python -X utf8 -I -m edubotics_robot --control <n>`` resolves although ``-I`` ignores
``PYTHONPATH``, the current directory and the user site. So does the arm link, ``-m edubotics_armlink``, whose client the
robot tier and the station are (C4-09), with spec B's protocol package beneath both.

ONE list, ``ROOTS``, read by both writers and by the tests (``native/tests/test_import_roots.py``):

* ``make_dev_venv.sh`` runs ``<venv python> -I import_roots.py --write-pth``: ONE ``.pth`` (``PTH_NAME``) in the
  venv's ``purelib``, each root as an absolute path into this checkout, which ``site`` appends after the venv's
  own packages (``site.addpackage``: a line naming a missing directory is skipped without a word, a line starting
  with ``import`` is executed);
* ``stage_base.ps1`` runs ``<staged python> -I import_roots.py --pth-lines <source root>`` and writes the lines
  into ``python313._pth`` right after the product's three; ``getpath`` takes every line as it stands (cut at its
  first ``#``, a missing directory kept), and that interpreter runs no ``site`` at all.

The capture process has an interpreter folder of its own (``python-capture``, C4-10): its ``._pth`` names its own site and
``CAPTURE_ROOTS``, what it leans on and nothing more, so the engine's OpenCV and numpy are on no path of it.

Appendix 1 A1 rule 1: ``native/engine/compat_ros`` reaches ``sys.path`` only through
``edubotics_robot.bootstrap.install()``, so no root is or lies inside it. A root is listed once it exists:
``native/host`` (C4-12) joins in the package that creates it. Listed earlier, the
same line would be skipped by ``site`` and kept by ``getpath``, two different ``sys.path`` for one list, and a
misspelt root would pass unseen; so every root must be a directory of this repository holding a package.

    python -I import_roots.py --write-pth                  the dev venv's .pth (refused outside a venv)
    python -I import_roots.py --pth-lines <source root>    the _pth lines, one absolute path each
    python -I import_roots.py --capture-pth-lines <source root>    those of the capture process's interpreter

Exit 0 written or printed; 1 refused (the reason on stderr). Standard library only.
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import sys
import sysconfig

# Repository-relative, forward slashes, in import order.
ROOTS = ("native/engine", "native/armlink", "native/protocol", "native/capture", "native/sandbox")
CAPTURE_ROOTS = ("native/engine", "native/capture")
PTH_NAME = "edubotics_native.pth"
REPO = Path(__file__).resolve().parents[2]
SHIM = "compat_ros"


class Refused(ValueError):
    """A root, a source root or a target the writers must not use."""


def pth_lines(source_root, roots=ROOTS) -> list[str]:
    """Each root under ``source_root`` as an absolute path; ``Refused`` for anything A1 rule 1, ``site`` or
    ``getpath`` would read otherwise than meant."""
    base = os.path.abspath(source_root)
    lines = []
    for root in roots:
        parts = root.split("/")
        if not root or root != root.strip() or "\\" in root or any(p in ("", ".", "..") for p in parts):
            raise Refused(f"{root!r} is not a repository-relative path with forward slashes")
        if SHIM in parts:
            raise Refused(f"{root!r} names {SHIM}: only edubotics_robot.bootstrap.install() puts it on sys.path")
        path = os.path.join(base, *parts)
        if any(c in path for c in "#\r\n"):
            raise Refused(f"{path!r} would not survive a path file (a '#' or a line break)")
        if not os.path.isdir(path):
            raise Refused(f"{path} is no directory")
        if not any(os.path.isfile(os.path.join(path, name, "__init__.py")) for name in os.listdir(path)):
            raise Refused(f"{path} holds no package")
        lines.append(path)
    return lines


def write_pth(purelib, *, in_venv: bool, source_root=REPO) -> Path:
    """Write ``PTH_NAME`` into ``purelib`` (a venv's) with ``pth_lines(source_root)``; ``Refused`` outside a venv,
    where it would change the interpreter every other program on the machine runs."""
    if not in_venv:
        raise Refused("not a venv: the import roots go into a development venv only (make_dev_venv.sh)")
    lines = pth_lines(source_root)
    target = Path(purelib) / PTH_NAME
    target.write_text("".join(line + "\n" for line in lines), encoding="utf-8")
    return target


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write-pth", action="store_true")
    mode.add_argument("--pth-lines", metavar="SOURCE_ROOT")
    mode.add_argument("--capture-pth-lines", metavar="SOURCE_ROOT")
    args = parser.parse_args(argv)
    try:
        if args.write_pth:
            target = write_pth(sysconfig.get_path("purelib"), in_venv=sys.prefix != sys.base_prefix)
            print(f"import_roots: {target}")
        else:
            of_capture = args.capture_pth_lines is not None
            for line in pth_lines(args.capture_pth_lines if of_capture else args.pth_lines,
                                  CAPTURE_ROOTS if of_capture else ROOTS):
                print(line)
    except Refused as error:
        print(f"import_roots: refused: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
