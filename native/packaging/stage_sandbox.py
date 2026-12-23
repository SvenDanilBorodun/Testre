# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Stages the sandbox's folder: everything of the app a student's program can read, and nothing else (spec C, C6-03).

    <staged python> -I stage_sandbox.py --destination <dir> --python <the staged base> [--jdk <an unpacked JDK>]

    <dir>\\python\\   an interpreter of its own: python.exe and python313.dll of the staged base, its standard library
                    without what is no use there, and a python313._pth that names the two folders beside it. The base's
                    one ._pth names the engine's packages and the app's own code too, no command-line flag undoes that
                    (CPython's getpath reads the file beside python313.dll before anything else), and a student's
                    program has no business with either.
    <dir>\\runner\\   today's launcher, its library and its limits (edubotics_sources.CODE_RUNNER), the sandbox's own
                    student_start.py, and edubotics.jar: the runner's Java, compiled HERE, outside the sandbox, with the
                    container image's -Xlint:all -Werror, and its SmokeMain run once
    <dir>\\jdk\\      a Java runtime of ``MODULES``, linked by the jlink of the JDK jdk.pin names; its two launchers are changed
                    (speak_utf8) and lose the publisher's signature: C7-01 signs them with the app's own

C7-01's build calls it after stage_base.ps1, with the interpreter that script staged; so do the Windows tests, on theirs. It
runs on any platform, with that platform's interpreter and JDK. The standard library only. Exit codes: 0 staged; 1 refused
or failed (the reason on stderr).
"""

from __future__ import annotations

import argparse
import compileall
import hashlib
import json
from pathlib import Path, PurePosixPath
import py_compile
import shutil
import struct
import subprocess
import sys
import tempfile
import urllib.request
import zipfile

PACKAGING = Path(__file__).resolve().parent
REPO = PACKAGING.parents[1]
sys.path.insert(0, str(REPO / "native" / "engine"))
import edubotics_sources  # noqa: E402

RUNNER = Path(edubotics_sources.abspath(edubotics_sources.CODE_RUNNER))
STUDENT_START = REPO / "native" / "sandbox" / "edubotics_sandbox" / "student_start.py"
SITECUSTOMIZE = STUDENT_START.with_name("sitecustomize.py")
PIN = PACKAGING / "jdk.pin"
# All of Java SE (owner 2026-12-23: a program of today's lessons runs), the compiler, and what else of the JDK a program can call
# in today's container: the languages other than English (German numbers and months), the codings, the default random numbers.
# Not the tools, and no incubator module: that one writes a warning at every start.
MODULES = ("java.se,jdk.charsets,jdk.compiler,jdk.crypto.ec,jdk.httpserver,jdk.localedata,jdk.management,jdk.net,jdk.random,"
           "jdk.unsupported,jdk.xml.dom")

INTERPRETER = ("python.exe", "python313.dll", "vcruntime140.dll", "vcruntime140_1.dll", "LICENSE.txt")
PTH = ("Lib", "DLLs")
# No package manager, no desktop toolkit, nothing that tests CPython: Ubuntu's python3 in today's container has none of it.
NOT_LIB = ("site-packages", "ensurepip", "venv", "idlelib", "tkinter", "turtledemo", "turtle.py", "test")
NOT_DLLS = ("_tkinter.pyd", "tcl86t.dll", "tk86t.dll", "zlib1.dll", "_test*.pyd", "_ctypes_test.pyd")
RUNNER_FILES = ("student_main.py", "runner_limits.py", "lib/robot.py", "lib/edubotics_debug.py")


CHANGES = """EduBotics changed two files of this Java runtime, bin/java.exe and bin/javac.exe: their manifest names UTF-8 as the
code page of the process, in the place of the entries for Windows Vista and Windows 7, and the publisher's signature, which
such a change breaks, is taken off. The change is made by native/packaging/stage_sandbox.py (speak_utf8). Everything else is
Eclipse Temurin's, as released.
"""


class Refused(Exception):
    """Something is not what this script stages."""


def stage_python(base: Path, target: Path) -> None:
    missing = [name for name in (*INTERPRETER, *PTH) if not (base / name).exists()]
    if missing:
        raise Refused(f"{base} is no staged interpreter: it has no {', '.join(missing)}")
    target.mkdir(parents=True)
    for name in INTERPRETER:
        shutil.copy2(base / name, target / name)
    shutil.copytree(base / "DLLs", target / "DLLs", ignore=shutil.ignore_patterns(*NOT_DLLS))
    shutil.copytree(base / "Lib", target / "Lib",
                    ignore=lambda folder, names: (*NOT_LIB, "__pycache__") if Path(folder) == base / "Lib" else ("__pycache__",))
    # Windows has no time zones of its own (today's container has): without them ZoneInfo("Europe/Berlin") fails.
    zones = sorted((base.parent / "site").glob("tzdata*"))
    if not any(folder.name == "tzdata" for folder in zones):
        raise Refused(f"{base.parent / 'site'} has no tzdata: it is stage_base.ps1's site of the engine")
    for folder in zones:
        shutil.copytree(folder, target / "Lib" / folder.name, ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copyfile(SITECUSTOMIZE, target / "Lib" / SITECUSTOMIZE.name)
    _compile(target / "Lib")
    # „import site": without it a program has no exit(), quit() or help(), and SITECUSTOMIZE is not read.
    (target / "python313._pth").write_text("".join(line + "\n" for line in (*PTH, "import site")), encoding="utf-8")


def stage_runner(target: Path) -> None:
    for name in RUNNER_FILES:
        (target / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(RUNNER / name, target / name)
    shutil.copyfile(STUDENT_START, target / STUDENT_START.name)
    _compile(target / "lib")


def _compile(folder: Path) -> None:
    """The container may write no bytecode, so without this every start would compile what it imports again. By hash, not by
    date: the archive's own bytecode is older than its sources, and an installer need not keep a file's date."""
    if not compileall.compile_dir(folder, quiet=2, invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH):
        raise Refused(f"{folder} does not compile")


def _run(*command) -> str:
    done = subprocess.run([str(part) for part in command], capture_output=True, text=True, encoding="utf-8",
                          errors="replace")
    if done.returncode:
        raise Refused(f"{Path(command[0]).name} ended with {done.returncode}: {(done.stderr or done.stdout).strip()}")
    return done.stdout


def stage_java(jdk: Path, target: Path, library: Path) -> None:
    """``library`` is a jar: on Windows javac takes a class from a folder only after ``Path.toRealPath``
    (``JavacFileManager.caseMapCheck``), which reads every folder from the drive's root on. The container may not, and
    javac then says that the package does not exist."""
    ending = ".exe" if sys.platform == "win32" else ""
    _run(jdk / "bin" / f"jlink{ending}", "--add-modules", MODULES, "--strip-debug", "--no-man-pages", "--no-header-files",
         "--output", target)
    if ending:
        for name in ("java.exe", "javac.exe"):
            speak_utf8(target / "bin" / name)
        (target / "legal" / "EDUBOTICS-CHANGES.txt").write_text(CHANGES, encoding="utf-8")
    library.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as classes:
        _run(jdk / "bin" / f"javac{ending}", "-Xlint:all", "-Werror", "-encoding", "UTF-8", "-d", classes,
             *sorted((RUNNER / "java").rglob("*.java")))
        # Written where it lies. JDK's own jar tool writes into the temp folder and moves the file, which then keeps the access
        # list of the place it was made in: the container could read everything here but this (run 51450109919).
        with zipfile.ZipFile(library, "w", zipfile.ZIP_DEFLATED) as jar:
            for path in sorted(Path(classes).rglob("*.class")):
                jar.write(path, path.relative_to(classes).as_posix())
    said = _run(target / "bin" / f"java{ending}", "-cp", library, "edubotics.SmokeMain")
    if "JAVA SMOKE OK" not in said:
        raise Refused(f"the runner's Java does not work on the linked runtime: {said.strip()}")


_UTF8 = b'<activeCodePage xmlns="http://schemas.microsoft.com/SMI/2019/WindowsSettings">UTF-8</activeCodePage>'
_SETTINGS_END = b"</asmv3:windowsSettings>"
_VISTA_AND_7 = (b'<supportedOS Id="{e2011457-1546-43c5-a5fe-008deee3d3f0}"></supportedOS>',
                b'<supportedOS Id="{35138b9a-5d96-4fbd-8e2d-a2440225f93a}"></supportedOS>')


def speak_utf8(program: Path) -> None:
    """Let a launcher of the JDK's run in UTF-8, whatever the PC's code page is. It asks Windows for its own path and for its
    command line in that page (jdk21u ``java_md.c``, ``main.c``), and the user's name is part of both: beside „Łukasz" a German
    PC's Java finds nothing. Windows takes a process's page from its manifest (10, 1903 and later), and OpenJDK names UTF-8
    as the way out itself (JDK-8337510). The manifest keeps its length, so nothing else in the file moves."""
    data = bytearray(program.read_bytes())
    start, end = data.find(b"<assembly "), data.find(b"</assembly>")
    if not 0 < start < end:
        raise Refused(f"{program.name} has no manifest")
    manifest = bytes(data[start:end])
    if manifest.count(_SETTINGS_END) != 1:
        raise Refused(f"{program.name}'s manifest has no place for the code page")
    for entry in _VISTA_AND_7:
        manifest = manifest.replace(entry, b"")
    manifest = manifest.replace(_SETTINGS_END, _UTF8 + _SETTINGS_END)
    if len(manifest) > end - start:
        raise Refused(f"{program.name}'s manifest has no room for the code page")
    data[start:end] = manifest.ljust(end - start)
    signature = int.from_bytes(data[0x3C:0x40], "little") + 24 + 112 + 4 * 8      # IMAGE_DIRECTORY_ENTRY_SECURITY of a PE32+
    where, size = struct.unpack_from("<II", data, signature)
    if where:
        if where + size != len(data):
            raise Refused(f"{program.name}'s signature is not at its end")
        struct.pack_into("<II", data, signature, 0, 0)
        del data[where:]
    program.write_bytes(data)


def fetch_jdk(folder: Path) -> Path:
    """The JDK ``jdk.pin`` names, downloaded and unpacked into ``folder``."""
    pin = json.loads(PIN.read_text(encoding="utf-8"))
    archive = folder / pin["file"]
    with urllib.request.urlopen(pin["url"], timeout=60) as answer, open(archive, "wb") as file:
        shutil.copyfileobj(answer, file)
    with open(archive, "rb") as file:
        found = hashlib.file_digest(file, "sha256").hexdigest()
    if found != pin["sha256"]:
        raise Refused(f"the JDK's archive hashes to {found}, jdk.pin says {pin['sha256']}")
    with zipfile.ZipFile(archive) as packed:
        outside = [name for name in packed.namelist()
                   if PurePosixPath(name).parts[:1] != (pin["archive_root"],) or ".." in name]
        if outside:
            raise Refused(f"the JDK's archive holds {outside[0]!r}")
        packed.extractall(folder)
    archive.unlink()
    return folder / pin["archive_root"]


def stage(destination: Path, base: Path, jdk: Path | None) -> None:
    if destination.exists() and any(destination.iterdir()):
        raise Refused(f"{destination} is not empty: a stage is built from nothing")
    if sys.implementation.cache_tag != "cpython-313":
        raise Refused(f"{sys.executable} is no Python 3.13: its bytecode would be none for the staged interpreter")
    stage_python(base, destination / "python")
    stage_runner(destination / "runner")
    with tempfile.TemporaryDirectory() as folder:
        stage_java(jdk or fetch_jdk(Path(folder)), destination / "jdk", destination / "runner" / "edubotics.jar")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--destination", type=Path, required=True)
    parser.add_argument("--python", type=Path, required=True, help="the folder stage_base.ps1 unpacked the interpreter into")
    parser.add_argument("--jdk", type=Path, help="an unpacked JDK 21 instead of the pinned download")
    args = parser.parse_args(argv)
    try:
        stage(args.destination, args.python.resolve(), args.jdk)
    except (Refused, OSError) as error:
        print(f"stage_sandbox: {error}", file=sys.stderr)
        return 1
    size = sum(path.stat().st_size for path in args.destination.rglob("*") if path.is_file())
    print(f"stage_sandbox: {args.destination}, {size // 1000000} MB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
