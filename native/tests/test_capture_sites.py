# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The two OpenCVs of the app, and which process has which (spec C, C4-10 (a), acceptance 8 and 9).

``opencv.check`` and the adapter on every platform; on the Windows leg the staged interpreters themselves, and the camera
modules' own tests in the capture process's.
"""

from __future__ import annotations

import ast
import json
from pathlib import Path
import re
import subprocess
import sys

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(REPO / "native" / part) for part in ("engine", "capture", "protocol")]
from edubotics_capture import mf_devices, opencv, texts_de  # noqa: E402
from edubotics_station import capture_adapter  # noqa: E402
import reference_paths  # noqa: E402

STAGE = Path(sys.executable).parents[1]          # on the Windows leg, whose tests run in the staged engine's interpreter
RAS = REPO / "robotis_ai_setup"
WITHIN_S = 120.0


# ── which one it is ──────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.depsfree
def test_the_versions_are_the_lock_s():
    lock = (REPO / "native" / "packaging" / "requirements-capture.win.lock").read_text("utf-8")
    assert dict(re.findall(r"^([\w-]+)==([\w.]+)", lock, re.M)) == opencv.VERSIONS


class Pc:
    """Windows with Media Foundation and the capture process's two distributions; a test takes a piece of it away."""

    def __init__(self, monkeypatch) -> None:
        import importlib.metadata as metadata
        import types

        self.opened: list = []
        self.built_in = True
        self.versions = dict(opencv.VERSIONS)
        self.providers = {"cv2": ["opencv-python"], "numpy": ["numpy"]}
        self.begun: list = []
        registry = types.ModuleType("cv2.videoio_registry")
        registry.isBackendBuiltIn = lambda backend: self.built_in
        registry.getBackends = lambda: [1400]
        cv2 = types.ModuleType("cv2")
        cv2.__version__, cv2.__file__, cv2.CAP_MSMF, cv2.videoio_registry = "5.0.0", "site-capture", 1400, registry
        cv2.VideoCapture = lambda *given: self.opened.append(given)
        self.modules = {"cv2": cv2, "cv2.videoio_registry": registry}
        for name, module in self.modules.items():
            monkeypatch.setitem(sys.modules, name, module)
        monkeypatch.setattr(sys, "platform", "win32")
        monkeypatch.setattr(mf_devices, "media_foundation_is_there", lambda: True)
        monkeypatch.setattr(mf_devices, "begin", lambda: self.begun.append(len(self.opened)))
        monkeypatch.setattr(metadata, "packages_distributions", lambda: self.providers)
        monkeypatch.setattr(metadata, "version", lambda name: self.versions[name])


@pytest.mark.depsfree
def test_the_right_one_opens_cameras(monkeypatch):
    pc = Pc(monkeypatch)
    verdict = opencv.check()
    assert (verdict.code, verdict.message) == ("", "") and "site-capture" in verdict.why
    assert pc.begun == [0] and pc.opened == [(-1, 1400)], "its part of Media Foundation starts after ours, on this thread"


@pytest.mark.depsfree
def test_the_hardware_transforms_are_off_before_opencv_is_loaded(monkeypatch):
    import builtins

    Pc(monkeypatch)
    monkeypatch.delenv(opencv.TRANSFORMS, raising=False)
    imports, real = {}, builtins.__import__

    def noted(name, *given):
        imports.setdefault(name, opencv.os.environ.get(opencv.TRANSFORMS))
        return real(name, *given)
    monkeypatch.setattr(builtins, "__import__", noted)
    opencv.check()
    assert imports["cv2"] == "0"


@pytest.mark.depsfree
def test_the_engine_s_opencv_is_found_out(monkeypatch):
    """``getBackends`` names Media Foundation in it as well (acceptance 8 asked that); it is built without."""
    pc = Pc(monkeypatch)
    pc.built_in = False
    assert opencv.check()[:2] == ("broken", texts_de.CAPTURE_BROKEN_DE) and pc.opened == []


@pytest.mark.depsfree
@pytest.mark.parametrize("providers, versions", [
    ({"cv2": ["opencv-python", "opencv-python-headless"], "numpy": ["numpy"]}, {}),
    ({"cv2": ["opencv-python-headless"], "numpy": ["numpy"]}, {}), ({"cv2": ["opencv-python"]}, {}),
    ({"cv2": ["opencv-python"], "numpy": ["numpy"]}, {"numpy": "1.26.4"}),
    ({"cv2": ["opencv-python"], "numpy": ["numpy"]}, {"opencv-python": "4.13.0.92"})])
def test_two_or_another_one_is_a_broken_installation(monkeypatch, providers, versions):
    pc = Pc(monkeypatch)
    pc.providers, pc.versions = providers, {**pc.versions, **versions}
    assert opencv.check().code == "broken" and pc.opened == []


@pytest.mark.depsfree
def test_a_windows_n_edition_is_told_what_it_lacks(monkeypatch):
    Pc(monkeypatch)
    monkeypatch.setattr(mf_devices, "media_foundation_is_there", lambda: False)
    assert opencv.check()[:2] == ("media_feature_pack", texts_de.CAPTURE_NO_MEDIA_DE)


@pytest.mark.depsfree
def test_an_opencv_that_does_not_load_is_no_media_feature_pack(monkeypatch):
    """A file somebody deleted or a scanner took: „install the Media Feature Pack“ would send the IT the wrong way."""
    Pc(monkeypatch)
    monkeypatch.setitem(sys.modules, "cv2", None)               # as an import that fails
    verdict = opencv.check()
    assert verdict.code == "broken" and "ModuleNotFoundError" in verdict.why


# ── how it is started ────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.depsfree
def test_the_station_starts_the_interpreter_beside_its_own(tmp_path, monkeypatch):
    ours = tmp_path / "python" / "python.exe"
    monkeypatch.setattr(sys, "executable", str(ours))
    argv = capture_adapter.Capture().argv(5, 7)
    assert argv[0] == str(ours), "a checkout has none"
    theirs = tmp_path / capture_adapter.FOLDER / "python.exe"
    theirs.parent.mkdir()
    theirs.touch()
    assert capture_adapter.Capture().argv(5, 7) == [str(theirs), *argv[1:]]
    assert argv[1:] == ["-X", "utf8", "-I", "-m", "edubotics_capture", "--control", "5", "--pictures", "7"]


@pytest.mark.depsfree
def test_the_stage_makes_the_folder_the_station_looks_for():
    stage = (REPO / "native" / "packaging" / "stage_base.ps1").read_text("utf-8-sig")
    assert f"'{capture_adapter.FOLDER}'" in stage


@pytest.mark.depsfree
def test_nothing_of_the_capture_process_reaches_for_the_engine_s_packages():
    """Its site has numpy and OpenCV and nothing else, so an import of anything more is a process that never starts."""
    allowed = {"numpy", "cv2", "edubotics_capture", "edubotics_proc", "edubotics_runtime", "edubotics_sources"} | set(
        sys.stdlib_module_names)
    for path in sorted((REPO / "native" / "capture").rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text("utf-8"))):
            names = [alias.name for alias in node.names] if isinstance(node, ast.Import) else (
                [node.module] if isinstance(node, ast.ImportFrom) and not node.level else [])
            assert {name.partition(".")[0] for name in names} <= allowed, (path.name, node.lineno)


@pytest.mark.depsfree
def test_it_starts_without_the_engine_s_packages():
    """The modules it takes from the engine and from the old GUI need none of them either: with every other one refused it
    loads, up to OpenCV itself."""
    program = """
import sys
sys.path[:0] = sys.argv[1:3]
class Refuses:
    def find_spec(self, name, path=None, target=None):
        if name.partition(".")[0] not in sys.stdlib_module_names and not name.startswith("edubotics_"):
            raise ImportError("refused: " + name)
sys.meta_path.insert(0, Refuses())
import edubotics_capture.__main__
from edubotics_capture import backend, bridge, cameras, mf_devices, opencv, ops, picture, previews, roles, today
print(opencv.check().code)
"""
    ran = subprocess.run([sys.executable, "-X", "utf8", "-I", "-c", program, str(REPO / "native" / "engine"),
                          str(REPO / "native" / "capture")], capture_output=True, text=True, timeout=WITHIN_S)
    assert ran.returncode == 0, ran.stderr
    assert ran.stdout.split() == ["broken" if sys.platform == "win32" else "not_windows"]


# ── the staged app ───────────────────────────────────────────────────────────────────────────────────────────

WHO = """
import importlib.metadata as metadata, json, sys
import cv2, numpy
from cv2 import videoio_registry
print(json.dumps({"cv2": cv2.__version__, "numpy": numpy.__version__, "file": cv2.__file__, "path": sys.path,
                  "built_in": videoio_registry.isBackendBuiltIn(cv2.CAP_MSMF),
                  "providers": sorted(set(metadata.packages_distributions()["cv2"]))}))
"""


def asked(folder: str, program: str, *arguments: str) -> str:
    ran = subprocess.run([str(STAGE / folder / "python.exe"), "-X", "utf8", "-I", "-c", program, *arguments],
                         capture_output=True, text=True, encoding="utf-8", timeout=WITHIN_S)
    assert ran.returncode == 0, ran.stdout + ran.stderr
    return ran.stdout


@pytest.mark.windows
@pytest.mark.parametrize("folder, site, provider, built_in", [
    (capture_adapter.FOLDER, "site-capture", "opencv-python", True), ("python", "site", "opencv-python-headless", False)])
def test_each_interpreter_has_its_one_opencv(folder, site, provider, built_in):
    """Acceptance 8, by the question that tells them apart."""
    said = json.loads(asked(folder, WHO))
    assert said["providers"] == [provider] and said["built_in"] is built_in
    assert Path(said["file"]).is_relative_to(STAGE / site)
    if built_in:
        assert opencv.VERSIONS["opencv-python"].startswith(said["cv2"]) and said["numpy"] == opencv.VERSIONS["numpy"]
        assert not [entry for entry in said["path"] if Path(entry) == STAGE / "site"]


@pytest.mark.windows
def test_the_product_s_process_can_open_cameras_on_this_windows():
    """``opencv.check`` by itself, and acceptance 10: the list as a standard user, in the order of OpenCV's positions. A
    runner has no camera; then no position opens."""
    program = """
import json
from edubotics_capture import mf_devices, opencv
verdict = opencv.check()
import cv2
there = mf_devices.plugged()
opens = [index for index in range(len(there) + 2) if cv2.VideoCapture(index, cv2.CAP_MSMF).isOpened()]
print(json.dumps([verdict.code, verdict.why, len(there), opens, mf_devices.why_not("nobody's link")]))
"""
    code, why, there, opens, why_not = json.loads(asked(capture_adapter.FOLDER, program).splitlines()[-1])
    assert code == "" and "site-capture" in why
    assert opens == list(range(there)) and why_not is None


@pytest.mark.depsfree
@pytest.mark.parametrize("module, function", [("capture/edubotics_capture/__main__", "main"), ("engine/edubotics_station/__main__", "main"),
                                              ("engine/edubotics_robot/__main__", "main"), ("engine/edubotics_robot/sidecar", "child_main")])
def test_every_process_with_pictures_keeps_them_out_of_crash_reports(module, function):
    """Before it takes any: the call is one of its ``main``'s own statements, not one of a branch."""
    tree = ast.parse((REPO / "native" / f"{module}.py").read_text("utf-8"))
    (main,) = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == function]
    assert "crash_report.keep_memory_out()" in [ast.unparse(statement) for statement in main.body]


@pytest.mark.windows
@pytest.mark.parametrize("folder", [capture_adapter.FOLDER, "python"])
def test_a_crash_report_holds_no_picture_of_a_classroom(folder):
    """Windows adds the memory of a program that crashed to its report, and a school may send those on."""
    program = """
import ctypes
from edubotics_proc import crash_report
kernel32, flags = ctypes.WinDLL("kernel32"), ctypes.c_uint32()
kernel32.GetCurrentProcess.restype = ctypes.c_void_p
def asked():
    return kernel32.WerGetFlags(ctypes.c_void_p(kernel32.GetCurrentProcess()), ctypes.byref(flags)), flags.value
print(asked()[1])
crash_report.keep_memory_out()
print(*asked())
"""
    assert asked(folder, program).split() == ["0", "0", "1"]


@pytest.mark.windows
def test_the_hardware_transforms_are_switched_off_where_opencv_looks():
    """The environment says something OpenCV cannot read as yes or no. Left alone, the open that asks for it says so; after
    ``opencv.check`` it does not: what stands there then is ours, written before the library was loaded."""
    program = """
import os, sys
from edubotics_capture import opencv
os.environ[opencv.TRANSFORMS] = "neither"
if sys.argv[1] == "ours":
    assert opencv.check().code == ""
import cv2
reader = cv2.VideoCapture()
reader.setExceptionMode(True)
try:
    reader.open("nobody.avi", cv2.CAP_MSMF)
except cv2.error as error:
    print(ascii(str(error)))
"""
    left_alone, ours = (asked(capture_adapter.FOLDER, program, which) for which in ("left alone", "ours"))
    assert opencv.TRANSFORMS in left_alone and "neither" in left_alone, left_alone
    assert opencv.TRANSFORMS not in ours and "neither" not in ours, ours


@pytest.mark.windows
@pytest.mark.parametrize("pattern", ["test_capture_clock.py", f"test_{Path(reference_paths.WIN_CAMERA).name}", "test_camera_bridge*.py", "test_scene_split.py",
                                     "test_scene_capture_worker.py", "test_scene_capture_owner_guard.py", "test_mf_devices.py"])
def test_the_camera_modules_own_tests_pass_on_its_opencv(pattern):
    """They were only ever run on the build machine's OpenCV; this is the one the pictures of a lesson go through."""
    program = """
import os, sys, unittest
os.chdir(sys.argv[1])
sys.path[:0] = [sys.argv[1], sys.argv[1] + "/tests"]
suite = unittest.defaultTestLoader.discover("tests", sys.argv[2])
result = unittest.TextTestRunner(verbosity=1).run(suite)
print(result.testsRun, len(result.skipped))
sys.exit(not result.wasSuccessful() or not result.testsRun)
"""
    ran, skipped = map(int, asked(capture_adapter.FOLDER, program, str(RAS), pattern).split()[-2:])
    assert ran > 5 and skipped < ran / 2, (ran, skipped)
