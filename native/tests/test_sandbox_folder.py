# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The one folder a program may write (spec C, C6-03; owner R1): a new one for every program, and nothing of the student's goes
with what is thrown away. Who finds what in it is ``test_sandbox_next_program.py``'s."""

from __future__ import annotations

from pathlib import Path
import re
import subprocess
import sys

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / name) for name in ("sandbox", "engine")]
from edubotics_sandbox import run_folder, win_spawn  # noqa: E402

pytestmark = pytest.mark.depsfree


@pytest.fixture
def folder(tmp_path, monkeypatch) -> Path:
    made = tmp_path / "Packages" / "edubotics.station.sandbox" / "AC"
    made.mkdir(parents=True)
    monkeypatch.setattr(run_folder, "RENEW_PAUSE_S", 0.01)
    monkeypatch.setattr(win_spawn, "open_container", lambda: made.mkdir(parents=True, exist_ok=True))
    return made


def _beside(folder: Path) -> list:
    return sorted(path.name for path in folder.parents[1].iterdir())


def test_the_last_ones_folder_goes_under_a_name_nobody_can_guess_and_then_from_the_disk(folder):
    (folder / "tief").mkdir()
    (folder / "tief" / "x.txt").write_text("x", encoding="utf-8")
    assert run_folder.renew(str(folder)) is True and list(folder.iterdir()) == []
    [name, moved] = _beside(folder)
    assert name == "edubotics.station.sandbox" and re.fullmatch(name + "-[0-9a-f]{32}", moved)
    assert (folder.parents[1] / moved / "AC" / "tief" / "x.txt").exists(), "the next one need not wait for the disk"
    (folder.parents[1] / (name + "-gehört-jemand-anderem")).mkdir()
    run_folder.throw_away(str(folder))
    assert _beside(folder) == [name, name + "-gehört-jemand-anderem"]


def test_a_folder_somebody_deleted_is_made_again(folder):
    folder.rmdir()
    folder.parent.rmdir()
    assert run_folder.renew(str(folder)) is True and folder.is_dir()


@pytest.mark.parametrize("lets_go_after, renewed", [(2, True), (99, False)])
def test_the_wait_for_what_somebody_holds_is_bounded(folder, monkeypatch, lets_go_after, renewed):
    """A scanner that has a file of it open: Windows moves the folder for nobody then."""
    tried, move = [], run_folder._move_away

    def held(package):
        tried.append(package)
        if len(tried) <= lets_go_after:
            raise PermissionError(32, "The process cannot access the file because it is being used by another process")
        move(package)
    monkeypatch.setattr(run_folder, "_move_away", held)
    assert run_folder.renew(str(folder), 5) is renewed and len(tried) == (3 if renewed else 5)


def test_a_pc_that_gives_no_container_is_no_folder_somebody_holds(folder, monkeypatch):
    def refuse():
        raise PermissionError(5, "CreateAppContainerProfile failed")
    monkeypatch.setattr(win_spawn, "open_container", refuse)
    with pytest.raises(PermissionError, match="CreateAppContainerProfile"):
        run_folder.renew(str(folder))


@pytest.mark.parametrize("where", ["in it", "the temp folder itself", "the folder itself"])
def test_a_folder_that_leads_to_the_students_own_takes_nothing_of_his_along(folder, tmp_path, where):
    """A junction, which needs no right on Windows, or a link elsewhere: what is thrown away is the link."""
    documents = tmp_path / "Dokumente"
    documents.mkdir()
    (documents / "Hausaufgabe.txt").write_text("fertig", encoding="utf-8")
    link = {"in it": folder / "weg", "the temp folder itself": folder / "Temp", "the folder itself": folder}[where]
    if where == "the folder itself":
        folder.rmdir()
    if sys.platform == "win32":
        subprocess.run(["cmd.exe", "/d", "/c", "mklink", "/J", str(link), str(documents)], check=True, capture_output=True, timeout=60)
    else:
        link.symlink_to(documents, target_is_directory=True)
    assert run_folder.renew(str(folder)) is True
    run_folder.throw_away(str(folder))
    assert (documents / "Hausaufgabe.txt").read_text(encoding="utf-8") == "fertig"
    assert _beside(folder) == ["edubotics.station.sandbox"] and folder.is_dir() and not folder.is_symlink()


def test_what_does_not_go_ends_nobody(folder):
    """A file a program made read-only, or shut: it lies where no program finds it."""
    (folder / "zu").mkdir()
    (folder / "zu" / "x.txt").write_text("x", encoding="utf-8")
    (folder / "zu").chmod(0o500)
    try:
        assert run_folder.renew(str(folder)) is True
        run_folder.throw_away(str(folder))
        assert list(folder.iterdir()) == []
    finally:
        for left in folder.parents[1].glob("*-*/AC/zu"):
            left.chmod(0o700)
