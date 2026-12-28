# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What the children of the self-test do (spec C, C7-01): how a file is judged, and one use of everything that loads more only then. The
host's half is ``test_selftest.py``, the installed app's ``test_installed_app.py``."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

import pytest

NATIVE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(NATIVE / "tests"), str(NATIVE / "tests" / "tools")]
import product_path  # noqa: E402
from edubotics_proc import loaded, spawn  # noqa: E402
from test_robot_tier_boot import product_python  # noqa: E402,F401  (a fixture)


@pytest.mark.depsfree
def test_each_file_is_named_before_it_is_touched_and_windows_judges_it(tmp_path, monkeypatch, capsys):
    for name in ("pkg/__init__.py", "pkg/good.cp313-win_amd64.pyd", "pkg/library.pyd", "pkg/shut.dll", "pkg.libs/there.dll", "pkg/readme.txt"):
        (tmp_path / "site" / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / "site" / name).touch()
    imported: list = []

    def load(path: str) -> None:
        if path.endswith("shut.dll"):
            error = OSError("blocked")
            error.winerror = 4551
            raise error
        if path.endswith("there.dll"):
            raise FileNotFoundError("Could not find module (or one of its dependencies)")

    def imports(name: str) -> None:
        imported.append(name)
        if name == "pkg.library":
            raise ImportError("no PyInit")
    monkeypatch.setattr(loaded, "HOME", tmp_path)
    monkeypatch.setattr(loaded.ctypes, "WinDLL", load, raising=False)
    monkeypatch.setattr(loaded.importlib, "import_module", imports)
    loaded.load_files("site")
    assert imported == ["pkg", "pkg.good", "pkg", "pkg.library", "pkg", "pkg.libs"], "the package first: it says where its libraries lie"
    assert [json.loads(line) for line in capsys.readouterr().out.splitlines()] == [
        {"at": "site/pkg/good.cp313-win_amd64.pyd"}, {"at": "site/pkg/library.pyd"},
        {"no_module": "site/pkg/library.pyd", "why": "ImportError: no PyInit"},
        {"at": "site/pkg/shut.dll"}, {"refused": "site/pkg/shut.dll", "error": 4551}, {"at": "site/pkg.libs/there.dll"},
        {"refused": "site/pkg.libs/there.dll", "error": 126}]


@pytest.mark.depsfree
@pytest.mark.parametrize("code, looked_at, says", [
    ("", ["site-capture/cv2/cv2.pyd", "site-capture/numpy/core.pyd"], []),
    ("media_feature_pack", ["site-capture/numpy/core.pyd"], [{"says": "Windows fehlt etwas."}])])
def test_a_windows_without_media_foundation_damages_nothing(tmp_path, monkeypatch, capsys, code, looked_at, says):
    """An N edition, as it is sold in the EU: OpenCV does not load there, and the installer took that for a part that is missing."""
    monkeypatch.syspath_prepend(str(NATIVE / "capture"))
    from edubotics_capture import opencv, self_test

    for name in ("cv2/cv2.pyd", "numpy/core.pyd"):
        (tmp_path / "site-capture" / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / "site-capture" / name).touch()
    monkeypatch.setattr(loaded, "HOME", tmp_path)
    monkeypatch.setattr(loaded.importlib, "import_module", lambda name: None)
    monkeypatch.setattr(opencv, "check", lambda: opencv.Verdict(code, "Windows fehlt etwas." if code else ""))
    assert self_test.main() == 0
    facts = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert [fact["at"] for fact in facts if "at" in fact and "/" in fact["at"]] == looked_at and [fact for fact in facts if "says" in fact] == says


@pytest.mark.stack
def test_everything_the_robot_tier_uses_is_used_once():
    done = subprocess.run([sys.executable, "-X", "utf8", "-I", "-c", product_path.CODE + "from edubotics_robot import self_test; self_test.use_it()"],
                          capture_output=True, text=True, encoding="utf-8", timeout=600)
    assert done.returncode == 0, done.stderr[-3000:]
    assert [json.loads(line)["at"] for line in done.stdout.splitlines() if line.startswith("{")] == [
        "the robot's node", "a film, written and read", "a JPEG, written and read", "a pass through torch", "a table, written and read", "the tag detector"]


@pytest.mark.stack
def test_the_station_is_started_and_ended_without_a_window(tmp_path, monkeypatch, product_python):  # noqa: F811
    """What an installation without a desktop tries instead: the real station, on a page of a few files."""
    from edubotics_host import selftest, texts_de
    from test_front_local_zone import write_web

    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.setattr(selftest, "HOME", tmp_path)
    (tmp_path / "local").mkdir()
    write_web(tmp_path)
    as_the_product = spawn.python_argv
    monkeypatch.setattr(spawn, "python_argv", lambda *rest: [str(product_python), *as_the_product(*rest)[1:]])
    assert (tmp_path / "web" / "web-manifest.json").is_file()
    assert selftest.station() == selftest.Part("station")
    (tmp_path / "web" / "index.html").unlink()
    part = selftest.station()
    assert part.fails and part.says == texts_de.NOT_STARTED_DE and str(tmp_path) not in str(part)


@pytest.mark.stack
def test_what_the_real_station_says_of_an_account_arrives_whole_and_names_nobody(tmp_path, monkeypatch, product_python):  # noqa: F811
    """The sentence goes from the station through the host's own reader: its umlauts have to arrive, or the name in it is not found."""
    from edubotics_host import selftest
    from edubotics_station import policy
    from test_front_local_zone import write_web

    local = tmp_path / "Jörg Müller" / "Local"
    (local / policy.STATION / "settings.json").mkdir(parents=True)               # nobody can read that as a file
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    monkeypatch.setenv("USERNAME", "jörg müller")
    monkeypatch.setattr(selftest, "HOME", tmp_path)
    write_web(tmp_path)
    as_the_product = spawn.python_argv
    monkeypatch.setattr(spawn, "python_argv", lambda *rest: [str(product_python), *as_the_product(*rest)[1:]])
    part = selftest.station()
    assert part.fails and "Die Einstellungen dieses Windows-Kontos lassen sich gerade nicht lesen" in part.says
    assert "%USERNAME%" in part.says and "\ufffd" not in part.says and not any(name in str(part).lower() for name in ("jörg", "müller")), part
