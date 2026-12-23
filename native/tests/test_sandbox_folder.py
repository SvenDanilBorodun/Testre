# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The one folder a student's program may write (spec C, C6-03 item 5; owner R1): what is in it is counted whole, and it is
emptied whole, by a process that has all the user's rights and must not be led astray by what a program laid there."""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
import time

import pytest

REPO = Path(__file__).resolve().parents[2]
for _root in ("native/sandbox", "native/engine"):
    sys.path.insert(0, str(REPO / _root))
from edubotics_sandbox import run_folder  # noqa: E402

WINDOWS = sys.platform == "win32"
KIB = 1024
SMALLEST = run_folder.SMALLEST_BYTES
MANY = 10 ** 9


@pytest.fixture
def folder(tmp_path):
    path = tmp_path / "edubotics.code" / "AC"
    (path / "Temp").mkdir(parents=True)
    return path


@pytest.fixture
def documents(tmp_path):
    """The student's own, which nothing may touch."""
    path = tmp_path / "Documents"
    path.mkdir()
    (path / "aufsatz.txt").write_text("x" * 100 * KIB, encoding="utf-8")
    yield path
    assert (path / "aufsatz.txt").read_text(encoding="utf-8") == "x" * 100 * KIB


def _link(target: Path, link: Path) -> None:
    """What a program without any right can make: a junction on Windows, a symbolic link elsewhere."""
    if WINDOWS:
        import _winapi
        _winapi.CreateJunction(str(target), str(link))
    else:
        link.symlink_to(target, target_is_directory=True)


@pytest.mark.depsfree
def test_everything_below_is_counted_and_nothing_twice(folder):
    (folder / "lauf" / "tief").mkdir(parents=True)
    (folder / "lauf" / "gross.bin").write_bytes(b"x" * 300 * KIB)
    (folder / "lauf" / "tief" / "klein.txt").write_bytes(b"x")
    (folder / "Temp" / "leer.txt").touch()
    # Temp, lauf, tief, klein.txt and leer.txt at the least an entry counts.
    assert run_folder.bytes_below(str(folder), MANY) == 300 * KIB + 5 * SMALLEST


@pytest.mark.depsfree
def test_a_file_that_is_still_being_written_counts_as_it_is(folder):
    with open(folder / "offen.bin", "wb", buffering=0) as file:
        file.write(b"x" * 500 * KIB)
        assert run_folder.bytes_below(str(folder), MANY) == 500 * KIB + SMALLEST


@pytest.mark.depsfree
def test_the_count_stops_once_it_is_enough(folder, monkeypatch):
    for number in range(300):
        (folder / f"{number}.txt").touch()
    asked = []
    count = run_folder._bytes_of
    monkeypatch.setattr(run_folder, "_bytes_of", lambda path: asked.append(path) or count(path))
    assert run_folder.bytes_below(str(folder), 10 * SMALLEST) == 11 * SMALLEST and len(asked) == 11


@pytest.mark.depsfree
def test_a_link_is_neither_followed_by_the_count_nor_by_the_broom(folder, documents):
    (folder / "lauf").mkdir()
    _link(documents, folder / "lauf" / "daheim")
    _link(documents, folder / "daheim")
    assert run_folder.bytes_below(str(folder), MANY) <= 4 * SMALLEST
    assert run_folder.empty(str(folder)) == [] and os.listdir(folder) == ["Temp"]


@pytest.mark.depsfree
def test_a_folder_that_leads_away_is_counted_and_not_looked_into(folder, monkeypatch):
    """A junction is a folder to ``DirEntry.is_dir`` even when no link is to be followed; here one is played by its number."""
    (folder / "weg").mkdir()
    (folder / "weg" / "gross.bin").write_bytes(b"x" * 500 * KIB)
    number = os.stat(folder / "weg").st_ino
    monkeypatch.setattr(run_folder, "_leads_away", lambda found: found.st_ino == number)
    assert run_folder.bytes_below(str(folder), MANY) == 2 * SMALLEST


@pytest.mark.depsfree
def test_a_temp_folder_that_leads_away_is_made_anew(folder, documents):
    (folder / "Temp").rmdir()
    _link(documents, folder / "Temp")
    assert run_folder.empty(str(folder)) == []
    assert not run_folder.is_link(str(folder / "Temp")) and os.listdir(folder / "Temp") == []


@pytest.mark.depsfree
@pytest.mark.parametrize("which", ["AC", "its parent"])
def test_a_container_folder_that_leads_away_is_not_emptied(tmp_path, documents, which):
    package = tmp_path / "Packages" / "edubotics.code"
    if which == "AC":
        package.mkdir(parents=True)
        _link(documents, package / "AC")
    else:
        package.parent.mkdir()
        (documents / "AC").mkdir()
        _link(documents, package)
    with pytest.raises(OSError, match="is a link"):
        run_folder.empty(str(package / "AC"))


@pytest.mark.depsfree
def test_the_temp_folder_stays_and_is_empty(folder):
    (folder / "Temp" / "a" / "b").mkdir(parents=True)
    (folder / "Temp" / "a" / "b" / "c.txt").write_text("x", encoding="utf-8")
    before = os.stat(folder / "Temp").st_ino
    assert run_folder.empty(str(folder)) == [] and os.listdir(folder / "Temp") == []
    assert os.stat(folder / "Temp").st_ino == before, "Windows gave it its access list and its label"


@pytest.mark.depsfree
def test_what_a_program_made_read_only_goes_too(folder):
    deep = folder / "zu" / "tief"
    deep.mkdir(parents=True)
    (deep / "fest.txt").write_text("x", encoding="utf-8")
    os.chmod(deep / "fest.txt", 0o400)
    os.chmod(folder / "zu", 0o500)
    os.chmod(deep, 0o500)
    try:
        assert run_folder.empty(str(folder)) == []
    finally:
        for path in (folder / "zu", deep):
            if path.exists():
                os.chmod(path, 0o700)


@pytest.mark.depsfree
def test_what_stays_is_named_and_the_wait_for_it_is_bounded(folder, monkeypatch):
    (folder / "bleibt").mkdir()
    (folder / "geht.txt").touch()
    monkeypatch.setattr(run_folder.shutil, "rmtree", lambda path, onexc: None)
    started = time.monotonic()
    assert run_folder.empty(str(folder)) == ["bleibt"]
    assert run_folder.REMOVE_TRIES * run_folder.REMOVE_PAUSE_S <= time.monotonic() - started < 10.0


@pytest.mark.windows
def test_a_hidden_stream_counts(folder):
    (folder / "klein.txt").write_bytes(b"x")
    with open(str(folder / "klein.txt") + ":versteckt", "wb") as stream:
        stream.write(b"x" * 400 * KIB)
    with open(str(folder / "Temp") + ":auch", "wb") as stream:
        stream.write(b"x" * 200 * KIB)
    assert run_folder.bytes_below(str(folder), MANY) == 600 * KIB + 1


@pytest.mark.windows
def test_a_file_opened_for_oneself_alone_still_counts(folder):
    """No sharing at all, what a program can ask of Windows for its own file."""
    import _winapi
    handle = _winapi.CreateFile(str(folder / "allein.bin"), _winapi.GENERIC_WRITE, 0, _winapi.NULL, 2, 0, _winapi.NULL)
    try:
        _winapi.WriteFile(handle, b"x" * 300 * KIB)
        assert run_folder.bytes_below(str(folder), MANY) == 300 * KIB + SMALLEST
    finally:
        _winapi.CloseHandle(handle)


@pytest.mark.windows
def test_what_a_program_shut_everybody_out_of_goes_too(folder):
    """An access list that names nobody, on a folder two deep and on the file in it: only the owner's right to write a new
    one is left."""
    deep = folder / "zu" / "tief"
    deep.mkdir(parents=True)
    (deep / "geheim.txt").write_text("x", encoding="utf-8")
    for path in (deep / "geheim.txt", deep, folder / "zu"):
        subprocess.run(["icacls", str(path), "/inheritance:r"], check=True, capture_output=True, timeout=60)
    with pytest.raises(PermissionError):
        os.listdir(folder / "zu")
    assert run_folder.empty(str(folder)) == []
