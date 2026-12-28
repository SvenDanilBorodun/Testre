# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Makes the app out of what the other stage scripts laid down (spec C, C7-01).

    <staged python> -I stage_app.py --stage <dir> --page <the page's build> --redist <Microsoft's folder> [--signed]

``<dir>`` holds what ``stage_base.ps1`` (``python``, ``python-capture``, ``site``, ``site-capture``), ``stage_sandbox.py`` and
``stage_host.py`` made. This adds

    app\\          the sources, out of HEAD and laid out as in the repository: ``edubotics_sources.SHIPPED`` is the one list
    web\\          the page, with the ``web-manifest.json`` the station serves from
    licences\\     the licence of the app and of everything of others in it
    build.json    what this is: version, commit, signed or not

and then: both interpreters find the sources by paths of their own, so the folder can lie anywhere; what only a compiler, a package
manager or a desktop toolkit reads is gone (half of the bytes, two fifths of the files); Microsoft's C++ runtime lies beside each
interpreter, because a pupil's PC may not have it; and every module is compiled, because under Program Files nobody can do it later.

It runs on any platform. The standard library, git and the repository only. Exit codes: 0 done; 1 refused (the reason on stderr).
"""

from __future__ import annotations

import argparse
import compileall
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import py_compile
import shutil
import subprocess
import sys

PACKAGING = Path(__file__).resolve().parent
REPO = PACKAGING.parents[1]
sys.path[:0] = [str(PACKAGING), str(REPO / "native" / "engine"), str(REPO / ".github" / "scripts")]
import edubotics_sources  # noqa: E402
import import_roots  # noqa: E402
import stage_sandbox  # noqa: E402
import third_party_python_notices as notices  # noqa: E402

RUNTIME_PIN, PYTHON_PIN = PACKAGING / "vcruntime.pin", PACKAGING / "python.pin"
NOTICES_DE = PACKAGING / "THIRD_PARTY_NOTICES.txt"
EULA = REPO / "robotis_ai_setup" / "installer" / "assets"
APP, WEB, LICENCES, BUILD = "app", "web", "licences", "build.json"
FOLDERS = ("python", "python-capture", "site", "site-capture", "sandbox", "host", APP, WEB, LICENCES)
SITES = ("site", "site-capture")
INTERPRETERS = {"python": import_roots.ROOTS, "python-capture": import_roots.CAPTURE_ROOTS}
# What the packages bring for whoever compiles against them, and programs nothing of ours starts (protoc, pip's and setuptools' launchers).
ONLY_TO_BUILD_WITH = (".lib", ".h", ".hpp", ".cuh", ".cu", ".inl", ".c", ".cc", ".cpp", ".f", ".f90", ".pyf", ".pxd", ".pyx", ".pxi", ".cmake",
                      ".exe")
FILMS_OF_OPENCV = "cv2/opencv_videoio_ffmpeg*.dll"        # OpenCV opens cameras here, by Windows' own way; films are PyAV's
OF_THE_BASE = ("include", "libs", "Scripts", "tcl", *(f"Lib/{name}" for name in stage_sandbox.NOT_LIB),
               *(f"DLLs/{name}" for name in stage_sandbox.NOT_DLLS))


class Refused(Exception):
    """This cannot become the app."""


# ── the sources ──────────────────────────────────────────────────────────────────────────────────────────────

def git(*arguments, given: bytes = b"") -> bytes:
    # On GitHub the checkout is the runner's, and the tests ask as a pupil: git takes that for an attack unless it is told.
    done = subprocess.run(["git", "--no-optional-locks", "-c", "safe.directory=*", "-C", str(REPO), *arguments], input=given, capture_output=True)
    if done.returncode:
        raise Refused(f"git {arguments[0]}: {done.stderr.decode('utf-8', 'replace').strip()}")
    return done.stdout


def of_head() -> dict[str, str]:
    """Every file of HEAD, with the name git gives its bytes."""
    found = {}
    for entry in git("ls-tree", "-r", "-z", "HEAD").decode("utf-8").split("\0"):
        if entry:
            what, _, path = entry.partition("\t")
            found[path] = what.split()[2]
    return found


def is_below(path: str, folder: str) -> bool:
    return path == folder or path.startswith(folder + "/")


def shipped(files: dict[str, str]) -> dict[str, str]:
    """Those of ``files`` the app has. ``Refused`` for one nobody decided about, and for a name in a list that means nothing."""
    left_out = [path for paths in edubotics_sources.NOT_SHIPPED.values() for path in paths]
    named = [*edubotics_sources.SHIPPED, *left_out]
    empty = [name for name in named if not any(is_below(path, name) for path in files)]
    twice = [path for path in files if sum(is_below(path, name) for name in named) > 1]
    undecided = [path for path in files if any(is_below(path, folder) for folder in edubotics_sources.DECIDED)
                 and not any(is_below(path, name) for name in named)]
    for what, paths in (("in neither list", undecided), ("in both lists or twice in one", twice), ("no file of HEAD", empty)):
        if paths:
            raise Refused(f"edubotics_sources.py, what the app ships: {what}: {', '.join(sorted(paths))}")
    return {path: blob for path, blob in files.items() if any(is_below(path, name) for name in edubotics_sources.SHIPPED)}


def all_is_committed() -> None:
    if changed := git("status", "--porcelain", "--", *edubotics_sources.SHIPPED).decode("utf-8", "replace").strip():
        raise Refused(f"not committed, so it would be missing in the app:\n{changed}")


def lay_sources(target: Path) -> None:
    """HEAD's own bytes, whatever a checkout does to line ends."""
    files = shipped(of_head())
    answer = git("cat-file", "--batch", given="".join(blob + "\n" for blob in files.values()).encode("ascii"))
    at = 0
    for path, blob in files.items():
        end = answer.index(b"\n", at)
        name, kind, size = answer[at:end].decode("ascii").split()
        if (name, kind) != (blob, "blob"):
            raise Refused(f"git has no bytes for {path}")
        file = target / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(answer[end + 1:end + 1 + int(size)])
        at = end + 1 + int(size) + 1


def find_them(stage: Path) -> None:
    """``stage_base.ps1`` wrote where the sources lie on the machine that builds. In the app they lie beside the interpreter."""
    for folder, roots in INTERPRETERS.items():
        path = stage / folder / "python313._pth"
        lines = path.read_text("utf-8").splitlines()
        for theirs, root in zip(import_roots.pth_lines(REPO, roots), roots):
            if lines.count(theirs) != 1:
                raise Refused(f"{folder}'s path file does not name {theirs}: it is not stage_base.ps1's of this checkout")
            lines[lines.index(theirs)] = "..\\" + "\\".join([APP, *root.split("/")])
        if elsewhere := [line for line in lines if not line.startswith("#") and (":" in line or line.startswith(("/", "\\")))]:
            raise Refused(f"{folder}'s path file names a place of this machine: {elsewhere[0]}")
        path.write_text("".join(line + "\n" for line in lines), encoding="utf-8", newline="\n")


# ── what is not the app's own code ───────────────────────────────────────────────────────────────────────────

def lay_page(build: Path, target: Path) -> None:
    """The page's build, and the list of its files: the station serves what stands in it and nothing else."""
    if not (build / "index.html").is_file():
        raise Refused(f"{build} is no build of the page")
    shutil.copytree(build, target)
    files = sorted(path.relative_to(target).as_posix() for path in target.rglob("*") if path.is_file())
    (target / "web-manifest.json").write_text(json.dumps({"files": files}, indent=1) + "\n", encoding="utf-8")


def leave_out(stage: Path) -> None:
    for name in SITES:
        for path in [*(stage / name).rglob("*")]:
            if path.suffix.lower() in ONLY_TO_BUILD_WITH and path.is_file() or path.relative_to(stage / name).match(FILMS_OF_OPENCV):
                path.unlink()
    for name in OF_THE_BASE:
        for path in [*(stage / "python").glob(name)]:
            shutil.rmtree(path) if path.is_dir() else path.unlink()
    for name in (*SITES, "python"):                          # what is empty now; the deepest first
        for path in sorted((stage / name).rglob("*"), reverse=True):
            if path.is_dir() and not any(path.iterdir()):
                path.rmdir()


def lay_runtime(redist: Path, stage: Path) -> None:
    """``test_stage_imports.py`` says which files are needed; ``vcruntime.pin`` says which bytes."""
    for name, digest in json.loads(RUNTIME_PIN.read_text("utf-8"))["files"].items():
        found = hashlib.sha256((redist / name).read_bytes()).hexdigest()
        if found != digest:
            raise Refused(f"{redist / name} hashes to {found}, vcruntime.pin says {digest}: a new one is pinned on purpose or not at all")
        for folder in INTERPRETERS:
            if (stage / folder / name).exists():
                raise Refused(f"the interpreter brings a {name} of its own: it leaves vcruntime.pin")
            shutil.copyfile(redist / name, stage / folder / name)


def lay_licences(stage: Path) -> None:
    """Our own licence, what stands in ``THIRD_PARTY_NOTICES.txt``, CPython's own page on the libraries in it (Doc/license.rst of its version:
    the interpreter's LICENSE.txt names none of them), and what no list can be written for by hand: each Python package with the licence it
    brings, and the interpreter's."""
    target = stage / LICENCES
    target.mkdir()
    shutil.copyfile(EULA / "license.txt", target / "LICENSE.txt")
    shutil.copyfile(NOTICES_DE, target / NOTICES_DE.name)
    shutil.copytree(EULA / "licenses", target / "licenses")
    shutil.copyfile(PACKAGING / f"python-{json.loads(PYTHON_PIN.read_text('utf-8'))['version']}-licenses.rst", target / "PYTHON.txt")
    base = stage / "python" / "LICENSE.txt"
    for name in SITES:                                       # numpy lies in both, in two versions
        packages = notices.collect(notices.md.distributions(path=[str(stage / name)]))
        if not packages:
            raise Refused(f"{name} holds no package")
        (target / name).mkdir()
        (target / name / "THIRD_PARTY_PYTHON.txt").write_text(notices.render(packages, (str(base), base.read_text("utf-8", "replace"))), encoding="utf-8")


def compile_all(stage: Path) -> None:
    """By hash and never asked again: an installer need not keep a file's date, and Python then compiles anew what it cannot write.
    A package may carry a file for another Python; one of ours may not."""
    for name in ("python/Lib", *SITES, APP):
        whole = compileall.compile_dir(stage / name, quiet=2, force=True, workers=0,
                                       invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH)
        if not whole and name == APP:
            raise Refused("a module of the app does not compile")


def make(stage: Path, page: Path, redist: Path, signed: bool) -> None:
    all_is_committed()
    lay_sources(stage / APP)
    find_them(stage)
    lay_page(page, stage / WEB)
    lay_licences(stage)
    leave_out(stage)
    lay_runtime(redist, stage)
    compile_all(stage)
    (stage / "stage.json").unlink()                          # stage_base.ps1's note of what it did, with this machine's folders
    said = {"schema": "edubotics-app/1", "version": (stage / APP / "VERSION").read_text("ascii").strip(),
            "commit": git("rev-parse", "HEAD").decode("ascii").strip(), "signed": signed}
    (stage / BUILD).write_text(json.dumps(said, indent=2) + "\n", encoding="utf-8")


# ── is it still what HEAD says? ──────────────────────────────────────────────────────────────────────────────

def differences(stage: Path) -> list[str]:
    """Where the staged app is not HEAD's (``app_source_parity.py``)."""
    wanted, found = shipped(of_head()), []
    there = {path.relative_to(stage / APP).as_posix(): path for path in (stage / APP).rglob("*") if path.is_file()}
    for path, blob in wanted.items():
        file = there.pop(path, None)
        if file is None:
            found.append(f"missing: {path}")
            continue
        content = file.read_bytes()
        if hashlib.sha1(b"blob %d\0" % len(content) + content).hexdigest() != blob:
            found.append(f"altered: {path}")
        if path.endswith(".py"):
            compiled = there.pop(importlib.util.cache_from_source(path).replace(os.sep, "/"), None)
            if compiled is None:
                found.append(f"not compiled: {path}")
            elif compiled.read_bytes()[8:16] != importlib.util.source_hash(content):       # Python itself does not look any more
                found.append(f"compiled from something else: {path}")
    found += [f"not of HEAD: {path}" for path in there]
    found += [f"nobody named the folder: {path.name}" for path in stage.iterdir() if path.name not in (*FOLDERS, BUILD, "firmware")]
    found += [f"missing: {name}" for name in (*FOLDERS, BUILD) if not (stage / name).exists()]
    return sorted(found)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--stage", type=Path, required=True)
    parser.add_argument("--page", type=Path, required=True, help="what `npm run build` made")
    parser.add_argument("--redist", type=Path, required=True, help="the folder Microsoft.VC143.CRT of Visual Studio's redistributables")
    parser.add_argument("--signed", action="store_true", help="every program of this build will be signed")
    args = parser.parse_args(argv)
    try:
        if sys.implementation.cache_tag != "cpython-313":
            raise Refused(f"{sys.executable} is no Python 3.13: its bytecode would be none for the app")
        make(args.stage.resolve(), args.page.resolve(), args.redist.resolve(), args.signed)
    except (Refused, import_roots.Refused, OSError, KeyError, ValueError) as error:
        print(f"stage_app: {error}", file=sys.stderr)
        return 1
    files = [path for path in args.stage.rglob("*") if path.is_file()]
    print(f"stage_app: {args.stage}, {len(files)} files, {sum(path.stat().st_size for path in files) // 1000000} MB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
