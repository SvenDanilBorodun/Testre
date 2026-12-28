# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What becomes the app (spec C, C7-01): ``stage_app.py`` on a small stage, over this repository's own HEAD. The whole one is built
and looked at by ``.github/workflows/native-build.yml``."""

from __future__ import annotations

import ast
import json
from pathlib import Path
import re
import runpy
import sys

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "native" / "packaging"))
import import_roots  # noqa: E402
import stage_app  # noqa: E402

sources = stage_app.edubotics_sources
pytestmark = pytest.mark.depsfree
NEVER = ("native/devboard", "native/bench", "native/spikes", "native/firmware", "native/tests", "native/packaging", "native/ci", "native/KEYS.md")
HEAD = stage_app.of_head()


# ── the list ─────────────────────────────────────────────────────────────────────────────────────────────────

def test_the_stage_list_names_every_source_tree():
    """Every place the engine reads code or data from, and every import root, is in the app, but for what a student's program gets."""
    ships = stage_app.shipped(HEAD)
    places = {name: value for name, value in vars(sources).items() if isinstance(value, str) and value in {*HEAD, *folders(HEAD)}}
    assert {"ACTIVATION_AGENT", "DRIVER_GEOMETRY", "GUI_APP", "INTERFACES", "CODE_TRANSPORT", "SERVER_CONFIG"} <= set(places)
    for name, place in {**places, **{root: root for root in (*import_roots.ROOTS, *sources.ROBOT_TIER_PATHS)}}.items():
        assert any(stage_app.is_below(path, place) for path in ships), f"{name}: nothing of {place} is in the app"
    assert "VERSION" in ships and "native/protocol/reference_paths.py" in ships


def folders(files) -> set:
    return {parent.as_posix() for path in files for parent in Path(path).parents}


def test_nothing_that_is_no_app_is_in_it():
    ships = stage_app.shipped(HEAD)
    assert [path for path in ships if any(stage_app.is_below(path, folder) for folder in NEVER)] == []
    assert [path for path in ships if "/test/" in path or Path(path).name.startswith(("test_", "Dockerfile"))] == []


@pytest.mark.parametrize("new", [
    "native/engine_of_tomorrow/__init__.py", "native/protocol/new.py", sources.ARM_CONTAINER + "/new_node.py", sources.GUI_APP + "/new.py",
    sources.CODE_RUNNER + "/new.py", sources.SERVER_PACKAGE_PARENT + "/new/config.yaml", sources.INTERFACES + "/action/New.action"])
def test_a_file_nobody_named_stops_the_build(new):
    with pytest.raises(stage_app.Refused, match="in neither list: " + re.escape(new)):
        stage_app.shipped({**HEAD, new: "0" * 40})


def test_a_new_module_of_a_package_is_in_the_app_without_a_word():
    assert "native/engine/edubotics_station/new.py" in stage_app.shipped({**HEAD, "native/engine/edubotics_station/new.py": "0" * 40})


def test_a_name_that_means_nothing_any_more_and_one_in_both_lists_stop_it(monkeypatch):
    monkeypatch.setattr(sources, "SHIPPED", (*sources.SHIPPED, "native/gone"))
    with pytest.raises(stage_app.Refused, match="no file of HEAD: native/gone"):
        stage_app.shipped(HEAD)
    monkeypatch.setattr(sources, "SHIPPED", (*sources.SHIPPED[:-1], "native/ci"))
    with pytest.raises(stage_app.Refused, match="in both lists or twice in one: native/ci/README.md"):
        stage_app.shipped(HEAD)


def test_no_module_of_the_app_imports_one_that_stays_behind():
    ships = stage_app.shipped(HEAD)
    behind = {path for path in HEAD if path.endswith(".py") and path not in ships
              and any(stage_app.is_below(path, folder) for folder in (sources.ARM_CONTAINER, sources.GUI_APP, "native/protocol"))}
    assert imported_from_behind({path: (REPO / path).read_text("utf-8") for path in ships if path.endswith(".py")}, behind) == []
    planted = {sources.GUI_APP + "/camera_bridge.py": "from . import constants, theme", sources.ARM_CONTAINER + "/scene_split.py": "import identify_arm"}
    assert len(imported_from_behind(planted, behind)) == 2, "it sees neither way"


def imported_from_behind(texts: dict, behind: set) -> list:
    found = []
    for path, text in texts.items():
        here = path.rpartition("/")[0]
        for node in ast.walk(ast.parse(text)):
            names = [alias.name for alias in node.names] if isinstance(node, (ast.Import, ast.ImportFrom)) else []
            if isinstance(node, ast.ImportFrom) and node.module:
                names.append(node.module)
            found += [f"{path}: {name}" for name in names if f"{here}/{name.split('.')[0]}.py" in behind]
    return found


# ── a small stage ────────────────────────────────────────────────────────────────────────────────────────────

SITE = {"numpy/__init__.py": "x = 1\n", "numpy/core.cp313-win_amd64.pyd": "pyd", "numpy/lib/npymath.lib": "", "torch/lib/dnnl.lib": "", "torch/lib/c10.dll": "",
        "cv2/cv2.pyd": "", "cv2/opencv_videoio_ffmpeg4130_64.dll": "",
        "torch/include/ATen/ATen.h": "", "torch/bin/protoc.exe": "", "torch/py.typed": "", "bin/f2py.exe": "",
        "numpy-1.dist-info/METADATA": "Metadata-Version: 2.1\nName: numpy\nVersion: 1\nLicense: BSD\n",
        "numpy-1.dist-info/RECORD": "numpy-1.dist-info/LICENSE.txt,,\n", "numpy-1.dist-info/LICENSE.txt": "Copyright NumPy"}
BASE = {"python.exe": "", "pythonw.exe": "", "python313.dll": "", "LICENSE.txt": "PSF", "Lib/os.py": "", "Lib/venv/__init__.py": "", "Lib/tkinter/__init__.py": "",
        "Lib/email/test/__init__.py": "", "Lib/site-packages/pip/__init__.py": "", "DLLs/_ssl.pyd": "", "DLLs/_tkinter.pyd": "", "DLLs/_testcapi.pyd": "",
        "tcl/tcl8.6/init.tcl": "", "include/Python.h": "", "libs/python313.lib": "", "Scripts/pip.exe": ""}


def lay(root: Path, files: dict) -> None:
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8")


def path_file(first, roots) -> str:
    return "".join(line + "\n" for line in ("# where it looks", *first, *import_roots.pth_lines(REPO, roots)))


@pytest.fixture
def parts(tmp_path, monkeypatch):
    """``(stage, page, redist)`` as the other scripts leave them."""
    stage, page, redist = tmp_path / "app-9.9.9", tmp_path / "build", tmp_path / "Microsoft.VC143.CRT"
    lay(stage / "python", {**BASE, "python313._pth": path_file(("Lib", "DLLs", "..\\site"), import_roots.ROOTS)})
    lay(stage / "python-capture", {"python.exe": "", "python313._pth": path_file(("..\\python\\Lib", "..\\site-capture"), import_roots.CAPTURE_ROOTS)})
    lay(stage / "site", SITE)
    lay(stage / "site-capture", {name.replace("-1.", "-2."): text.replace("Version: 1", "Version: 2").replace("numpy-1", "numpy-2") for name, text in SITE.items()})
    lay(stage, {"sandbox/python/python.exe": "", "host/EduBotics.ico": "", "stage.json": "{}"})
    lay(page, {"index.html": "<html>", "static/js/app-1.js": "", "version.json": "{}"})
    lay(redist, {"msvcp140.dll": "runtime"})
    pin = tmp_path / "vcruntime.pin"
    pin.write_text(json.dumps({"files": {"msvcp140.dll": stage_app.hashlib.sha256(b"runtime").hexdigest()}}), encoding="utf-8")
    monkeypatch.setattr(stage_app, "RUNTIME_PIN", pin)
    monkeypatch.setattr(stage_app, "all_is_committed", lambda: None)             # whoever works on it has not committed
    return stage, page, redist


@pytest.fixture
def made(parts):
    stage_app.make(*parts, signed=False)
    return parts[0]


def test_the_app_is_whole(made):
    assert {path.name for path in made.iterdir()} == {*stage_app.FOLDERS, "build.json"}
    assert stage_app.differences(made) == []
    said = json.loads((made / "build.json").read_text("utf-8"))
    assert said == {"schema": "edubotics-app/1", "version": (REPO / "VERSION").read_text("ascii").strip(),
                    "commit": stage_app.git("rev-parse", "HEAD").decode().strip(), "signed": False}


def test_the_tables_of_the_app_hold_where_it_lies(made):
    """``edubotics_sources`` of the app finds every file of it in the app itself."""
    theirs = runpy.run_path(str(made / "app" / "native" / "engine" / "edubotics_sources.py"))
    assert Path(theirs["REPO_ROOT"]) == made / "app"
    assert Path(theirs["abspath"]("VERSION")).read_text("ascii") == (REPO / "VERSION").read_text("ascii")
    for name in ("DRIVER_NODE", "TOKEN_STORE", "SCENE_FIXTURE", "CODE_TRANSPORT"):
        assert Path(theirs["abspath"](theirs[name])).is_file(), name


def test_both_interpreters_look_beside_themselves_and_nowhere_else(made):
    lines = (made / "python" / "python313._pth").read_text("utf-8").splitlines()
    assert lines[1:] == ["Lib", "DLLs", "..\\site", *("..\\app\\" + root.replace("/", "\\") for root in import_roots.ROOTS)]
    lines = (made / "python-capture" / "python313._pth").read_text("utf-8").splitlines()
    assert lines[1:] == ["..\\python\\Lib", "..\\site-capture", "..\\app\\native\\engine", "..\\app\\native\\capture"]
    assert all((made / "python" / line.replace("\\", "/")).is_dir() for line in lines[3:])


@pytest.mark.parametrize("line, says", [("C:\\somewhere\\else", "names a place of this machine"), ("/opt/x", "names a place of this machine")])
def test_a_path_of_the_building_machine_stops_it(parts, line, says):
    file = parts[0] / "python" / "python313._pth"
    file.write_text(file.read_text("utf-8") + line + "\n", encoding="utf-8")
    with pytest.raises(stage_app.Refused, match=says):
        stage_app.find_them(parts[0])


def test_a_path_file_of_another_checkout_stops_it(parts):
    file = parts[0] / "python-capture" / "python313._pth"
    file.write_text("Lib\n", encoding="utf-8")
    with pytest.raises(stage_app.Refused, match="not stage_base.ps1's of this checkout"):
        stage_app.find_them(parts[0])


def test_what_only_a_compiler_reads_is_gone_and_nothing_else(made):
    left = {path.relative_to(made / "site").as_posix() for path in (made / "site").rglob("*") if "__pycache__" not in path.parts and path.is_file()}
    assert left == {"numpy/__init__.py", "numpy/core.cp313-win_amd64.pyd", "torch/lib/c10.dll", "torch/py.typed", "cv2/cv2.pyd",
                    "numpy-1.dist-info/METADATA", "numpy-1.dist-info/RECORD", "numpy-1.dist-info/LICENSE.txt"}
    assert not (made / "site" / "torch" / "include").exists() and not (made / "site" / "bin").exists(), "empty folders stay"
    base = {path.relative_to(made / "python").as_posix() for path in (made / "python").rglob("*") if "__pycache__" not in path.parts and path.is_file()}
    assert base == {"python.exe", "pythonw.exe", "python313.dll", "python313._pth", "msvcp140.dll", "LICENSE.txt", "Lib/os.py", "Lib/email/test/__init__.py",
                    "DLLs/_ssl.pyd"}


def test_microsofts_runtime_lies_beside_each_interpreter_and_only_the_pinned_one(parts):
    stage, _, redist = parts
    stage_app.lay_runtime(redist, stage)
    assert all((stage / name / "msvcp140.dll").read_text() == "runtime" for name in stage_app.INTERPRETERS)
    with pytest.raises(stage_app.Refused, match="brings a msvcp140.dll of its own"):
        stage_app.lay_runtime(redist, stage)
    (redist / "msvcp140.dll").write_text("another")
    with pytest.raises(stage_app.Refused, match="hashes to .*, vcruntime.pin says"):
        stage_app.lay_runtime(redist, stage)


def test_the_page_comes_with_the_list_the_station_serves_from(made):
    assert json.loads((made / "web" / "web-manifest.json").read_text("utf-8")) == {"files": ["index.html", "static/js/app-1.js", "version.json"]}


def test_a_folder_that_is_no_page_stops_it(parts):
    (parts[1] / "index.html").unlink()
    with pytest.raises(stage_app.Refused, match="no build of the page"):
        stage_app.lay_page(parts[1], parts[0] / "web")


def test_what_nobody_has_committed_stops_it(monkeypatch):
    monkeypatch.setattr(stage_app, "git", lambda *arguments, given=b"": b" M native/host/x.py\n")
    with pytest.raises(stage_app.Refused, match="not committed.*\n.*native/host/x.py"):
        stage_app.all_is_committed()


# ── what the parity check sees ───────────────────────────────────────────────────────────────────────────────

def _change(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


@pytest.mark.parametrize("does, says", [
    (lambda app: _change(app / "app/native/host/edubotics_host/host.py", "pass\n"), "altered: native/host/edubotics_host/host.py"),
    (lambda app: (app / "app/VERSION").unlink(), "missing: VERSION"),
    (lambda app: _change(app / "app/native/devboard/__init__.py", ""), "not of HEAD: native/devboard/__init__.py"),
    (lambda app: _change(app / "app/native/bench/lib/x.py", ""), "not of HEAD: native/bench/lib/x.py"),
    (lambda app: _change(app / "app/native/engine/edubotics_station/__pycache__/gone.cpython-313.pyc", ""), "not of HEAD: "),
    (lambda app: _change(app / "tests/x.py", ""), "nobody named the folder: tests"),
    (lambda app: (app / "build.json").unlink(), "missing: build.json"),
])
def test_the_parity_check_sees(made, does, says):
    does(made)
    assert any(line.startswith(says) for line in stage_app.differences(made)), stage_app.differences(made)


def test_the_parity_check_reads_the_bytecode_python_no_longer_compares(made):
    source = "native/host/edubotics_host/texts_de.py"
    compiled = made / "app" / stage_app.importlib.util.cache_from_source(source)
    other = made / "app" / stage_app.importlib.util.cache_from_source("native/host/edubotics_host/machine.py")
    compiled.write_bytes(other.read_bytes())
    assert stage_app.differences(made) == [f"compiled from something else: {source}"]
    compiled.unlink()
    assert stage_app.differences(made) == [f"not compiled: {source}"]


# ── the licences ─────────────────────────────────────────────────────────────────────────────────────────────

def test_the_libraries_in_the_interpreter_bring_their_words(made):
    """python-build-standalone's LICENSE.txt is Python's alone. CPython's own page of this very version has the others; a new pin needs its page."""
    text = (made / "licences" / "PYTHON.txt").read_text("utf-8")
    for name, words in {"OpenSSL": "Apache License", "expat": "Thai Open Source Software Center", "libffi": "Red Hat, Inc and others",
                        "zlib": "Jean-loup Gailly and Mark Adler", "libmpdec": "Stefan Krah"}.items():
        assert f"\n{name}\n" in text and words in text, name
    assert "licences\\PYTHON.txt" in (made / "licences" / "THIRD_PARTY_NOTICES.txt").read_text("utf-8")


def test_every_part_of_others_is_named(made):
    """What no package manager knows is named by hand, and this holds the text to the tree: the vendored and the made files, the
    definitions of ROS, and what the other stage scripts fetch."""
    text = (made / "licences" / "THIRD_PARTY_NOTICES.txt").read_text("utf-8")
    flat = " ".join(text.replace("\\", "/").split())
    headers = runpy.run_path(str(REPO / "robotis_ai_setup" / "tests" / "test_native_protocol_headers.py"))
    for path in (*headers["THIRD_PARTY"], *headers["GENERATED"]):
        assert Path(path).name in flat and f"app/{Path(path).parent.as_posix()}" in flat, path
    for path, theirs in headers["GENERATED"].items():
        assert Path(theirs[0]).name in flat, path
    beside = set(re.findall(r'target / "([\w.-]+)"\)\.write_bytes', (REPO / "native/packaging/stage_host.py").read_text("utf-8")))
    assert beside == {"WebView2Loader.dll", "WebView2-LICENSE.txt", "WebView2-NOTICE.txt"} and all(f"host/{name}" in flat for name in beside)
    for name in ("app/native/engine/edubotics_idl/std", "sandbox/jdk/legal", "EDUBOTICS-CHANGES.txt", "msvcp140.dll", "web/third-party-licenses.txt"):
        assert name in flat, name
    for name in re.findall(r"app/native/\S+", flat):
        assert (made / name.rstrip(",;.)")).exists(), f"{name} is named and not there"


def test_each_package_folder_has_its_own_list(made):
    """numpy lies in both, in two versions: one list would hold one of them."""
    for site, version in (("site", "numpy 1"), ("site-capture", "numpy 2")):
        said = (made / "licences" / site / "THIRD_PARTY_PYTHON.txt").read_text("utf-8")
        assert version in said and "Copyright NumPy" in said and "PSF" in said
    assert (made / "licences" / "LICENSE.txt").is_file() and (made / "licences" / "licenses" / "GPL-2.0-only.txt").is_file()
