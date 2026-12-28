# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Does the app bring every library its programs load (spec C, C7-01, F-7)? GitHub's machines have Visual Studio and with it Microsoft's
C++ runtime, so an app that runs there proves nothing for a pupil's PC. This reads the import table of every program and library of the
built app instead: each name is a file of the app in reach of whoever asks for it, or a part of Windows itself."""

from __future__ import annotations

import os
from pathlib import Path
import sys

import pytest

# Which folders one process of the app can load a library from; the first folder of a file's path decides whose it is.
WORLDS = {
    "python": ("python", "site"), "site": ("python", "site"), "host": ("host", "python"),
    "python-capture": ("python-capture", "python/DLLs", "site-capture"), "site-capture": ("python-capture", "python/DLLs", "site-capture"),
    "sandbox/python": ("sandbox/python",), "sandbox/jdk": ("sandbox/jdk",),
}
# Windows' own, on every edition. Microsoft's C++ runtime is not among them, and that is the point. DirectSound is Java's sound alone, and a
# pupil's program has none.
WINDOWS = frozenset(name if "." in name else f"{name}.dll" for name in """
advapi32 authz avicap32 avrt bcrypt bcryptprimitives cabinet cfgmgr32 combase comctl32 comdlg32 crypt32 cryptbase d3d11 d3d12 dbghelp dnsapi dwmapi
dsound dwrite dxgi gdi32 gdiplus imagehlp imm32 iphlpapi kernel32 kernelbase mpr mswsock msimg32 msvcrt ncrypt netapi32 normaliz ntdll ole32
oleaut32 opengl32 pdh powrprof propsys psapi rpcrt4 secur32 setupapi shcore shell32 shlwapi synchronization user32 userenv usp10 uxtheme version
webservices winhttp wininet winmm winspool.drv wintrust ws2_32 wsock32 wtsapi32
""".split())
# An N edition, which is Windows as it is sold in the EU, has these only with Microsoft's Media Feature Pack. The cameras need them, and say so
# (edubotics_capture/opencv.py); nothing else may, or the app does not start there.
MEDIA, OF_THE_CAMERAS = frozenset(("mf.dll", "mfplat.dll", "mfreadwrite.dll")), "site-capture/cv2/"
SETS = ("api-ms-win-", "ext-ms-")


def world_of(path: str) -> tuple:
    for start in ("sandbox/python", "sandbox/jdk", *WORLDS):
        if path.startswith(start + "/"):
            return WORLDS[start]
    raise AssertionError(f"{path}: nobody says which process loads it")


def unresolved(imports: dict) -> dict:
    """``imports``: each program's path in the app and the names it asks for. What is left: name -> who asks."""
    inside = {world: {Path(path).name.lower() for path in imports if any(path.startswith(folder + "/") for folder in world)}
              for world in set(WORLDS.values())}
    missing: dict = {}
    for path, names in imports.items():
        for name in {name.lower() for name in names}:
            windows = name in WINDOWS or name.startswith(SETS) or name in MEDIA and path.startswith(OF_THE_CAMERAS)
            if name not in inside[world_of(path)] and not windows:
                missing.setdefault(name, []).append(path)
    return missing


def imports_of(app: Path) -> dict:
    import pefile

    found = {}
    for path in app.rglob("*"):
        if path.suffix.lower() in (".exe", ".dll", ".pyd") and path.is_file():
            with pefile.PE(str(path), fast_load=True) as program:
                program.parse_data_directories([1, 13])                      # the imports, and those that wait until they are used
                tables = [*getattr(program, "DIRECTORY_ENTRY_IMPORT", ()), *getattr(program, "DIRECTORY_ENTRY_DELAY_IMPORT", ())]
                found[path.relative_to(app).as_posix()] = [table.dll.decode("ascii") for table in tables]
    return found


APP = {"python/python.exe": ["python313.dll", "KERNEL32.dll", "api-ms-win-crt-runtime-l1-1-0.dll"], "python/python313.dll": ["VCRUNTIME140.dll"],
       "python/vcruntime140.dll": [], "python/msvcp140.dll": ["vcruntime140.dll"], "site/torch/lib/c10.dll": ["MSVCP140.dll"],
       "python-capture/python.exe": [], "python-capture/msvcp140.dll": [], "site-capture/cv2/cv2.pyd": ["MSVCP140.dll", "MFPlat.DLL"]}


@pytest.mark.depsfree
def test_an_app_that_brings_its_runtime_misses_nothing():
    assert unresolved(APP) == {}


@pytest.mark.depsfree
@pytest.mark.parametrize("gone, asks", [("python/msvcp140.dll", "site/torch/lib/c10.dll"), ("python-capture/msvcp140.dll", "site-capture/cv2/cv2.pyd")])
def test_a_missing_runtime_is_seen_beside_each_interpreter(gone, asks):
    assert unresolved({path: names for path, names in APP.items() if path != gone}) == {"msvcp140.dll": [asks]}


@pytest.mark.depsfree
def test_a_library_of_the_wrong_process_helps_nobody():
    planted = {**APP, "site/numpy/core.pyd": ["openblas.dll"], "site-capture/numpy.libs/openblas.dll": []}
    assert unresolved(planted) == {"openblas.dll": ["site/numpy/core.pyd"]}


@pytest.mark.depsfree
def test_only_the_cameras_need_what_an_n_edition_lacks():
    planted = {**APP, "site/cv2/cv2.pyd": ["MFPlat.DLL"], "sandbox/jdk/bin/awt.dll": ["WINSPOOL.DRV"]}
    assert unresolved(planted) == {"mfplat.dll": ["site/cv2/cv2.pyd"]}


@pytest.fixture(scope="module")
def built() -> dict:
    return imports_of(Path(os.environ["EDUBOTICS_APP"]))


@pytest.mark.app
def test_the_built_app_brings_every_library_its_programs_load(built):
    assert len(built) > 300, "it looked at next to nothing"
    missing = unresolved(built)
    assert missing == {}, "\n".join(f"{name}: {asks[:5]}" for name, asks in sorted(missing.items()))


@pytest.mark.app
def test_without_the_runtime_the_built_app_would_miss_it(built):
    """The check has teeth on the real tables too."""
    left = {path: names for path, names in built.items() if not path.endswith("/msvcp140.dll")}
    assert "msvcp140.dll" in unresolved(left)


if __name__ == "__main__":
    print(unresolved(imports_of(Path(sys.argv[1]))))
