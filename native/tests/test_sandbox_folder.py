# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The one folder a student's program may write (spec C, C6-03 item 5; owner R1): what is in it is counted whole, and it is
moved away whole and deleted, by a process that has all the user's rights and must not be led astray by what a program laid
there. Pairs of programs, one after the other, are ``test_sandbox_next_program.py``'s."""

from __future__ import annotations

import os
from pathlib import Path
import sys
import time

import pytest

REPO = Path(__file__).resolve().parents[2]
for _root in ("native/sandbox", "native/engine", "native/tests/tools"):
    sys.path.insert(0, str(REPO / _root))
from asked_to_wait import AskedToWait, Wait  # noqa: E402
from edubotics_sandbox import run_folder  # noqa: E402

WINDOWS = sys.platform == "win32"
KIB = 1024
SMALLEST = run_folder.SMALLEST_BYTES
MANY = 10 ** 9


@pytest.fixture
def folder(tmp_path):
    path = tmp_path / "Packages" / "edubotics.code" / "AC"
    (path / "Temp").mkdir(parents=True)
    return path


def _make(folder: Path) -> None:
    """Windows, for ``renew``."""
    (folder / "Temp").mkdir(parents=True, exist_ok=True)


def _thrown_away(folder: Path) -> list:
    """The folder moved away, a new one there, the old one deleted; what stays is answered."""
    before = os.stat(folder).st_ino
    assert run_folder.renew(str(folder), lambda: _make(folder)) is True
    assert os.listdir(folder) == ["Temp"] and os.listdir(folder / "Temp") == [] and (WINDOWS or os.stat(folder).st_ino != before)
    left = run_folder.throw_away(str(folder))
    assert sorted(os.listdir(folder.parents[1])) == ["edubotics.code", *left]
    return left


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
def test_a_link_is_neither_followed_by_the_count_nor_by_the_deletion(folder, documents):
    (folder / "lauf").mkdir()
    _link(documents, folder / "lauf" / "daheim")
    _link(documents, folder / "daheim")
    assert run_folder.bytes_below(str(folder), MANY) <= 4 * SMALLEST
    assert _thrown_away(folder) == []


@pytest.mark.depsfree
@pytest.mark.skipif(WINDOWS, reason="a folder's entry has no number there; the test above lays a real junction")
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
    assert _thrown_away(folder) == [] and not run_folder.is_link(str(folder / "Temp"))


@pytest.mark.depsfree
@pytest.mark.parametrize("held", [False, True])
def test_a_container_folder_that_leads_away_is_moved_and_not_entered(folder, documents, monkeypatch, held):
    """Also while it cannot be moved for a moment, when its content is deleted instead."""
    (folder / "Temp").rmdir()
    folder.rmdir()
    _link(documents, folder)
    if held:
        move, refusals = run_folder._move_away, [1, 1]

        def refused(package):
            if refusals:
                refusals.pop()
                raise PermissionError(5, "Access is denied")
            move(package)
        monkeypatch.setattr(run_folder, "_move_away", refused)
    assert _thrown_away(folder) == []


@pytest.mark.depsfree
@pytest.mark.skipif(WINDOWS, reason="a program there has no right to make a link to a file")
def test_a_link_to_a_file_counts_as_a_link(folder, documents):
    (folder / "aufsatz").symlink_to(documents / "aufsatz.txt")
    assert run_folder.bytes_below(str(folder), MANY) == 2 * SMALLEST


@pytest.mark.depsfree
def test_what_nobody_may_look_at_still_counts(folder, monkeypatch):
    (folder / "zu.bin").touch()

    def refused(_path):
        raise PermissionError(5, "Access is denied")
    monkeypatch.setattr(run_folder, "_bytes_of", refused)
    assert run_folder.bytes_below(str(folder), MANY) == 2 * SMALLEST


@pytest.mark.depsfree
def test_a_link_that_does_not_go_opens_nothing_of_the_student_up(folder, documents, monkeypatch):
    """What cannot be deleted is given every right and tried again; of a link that would be its target's."""
    link = folder / "aufsatz"
    if WINDOWS:
        _link(documents, link)
    else:
        link.symlink_to(documents / "aufsatz.txt")
    opened = []
    monkeypatch.setattr(run_folder.os, "chmod", lambda path, mode: opened.append(path))
    monkeypatch.setattr(run_folder.win_acl, "let_everybody_in", opened.append)
    monkeypatch.setattr(run_folder.os, "unlink", _refuses_once(run_folder.os.unlink))
    assert run_folder._removed(str(link)) is True and opened == []


@pytest.mark.depsfree
def test_what_is_locked_is_opened_before_anything_else_is_asked_of_it(folder, monkeypatch):
    """Windows asks for a right to change even the read-only mark, and a locked file refuses it. The owner may still write a
    new list, so that comes first (run 51450109919: the other way round, every locked folder stayed for good)."""
    deep = [folder / "zu"]
    while len(deep) < 7:                     # folders locked inside each other: with the file in the last one, eight levels
        deep.append(deep[-1] / "zu")
    deep[-1].mkdir(parents=True)
    (deep[-1] / "geheim.txt").write_text("x", encoding="utf-8")
    locked, chmod = {str(deep[-1] / "geheim.txt"), *map(str, deep)}, os.chmod
    unlink, rmdir, scandir = os.unlink, os.rmdir, os.scandir

    def asks(action):
        def do(path, *more, **options):
            if str(path) in locked:
                raise PermissionError(13, "Access is denied", str(path))
            return action(path, *more, **options)
        return do
    monkeypatch.setattr(run_folder.sys, "platform", "win32")
    monkeypatch.setattr(run_folder, "spelled", str)
    monkeypatch.setattr(run_folder.win_acl, "let_everybody_in", locked.discard)
    for name, action in (("chmod", chmod), ("unlink", unlink), ("rmdir", rmdir), ("scandir", scandir)):
        monkeypatch.setattr(run_folder.os, name, asks(action))
    monkeypatch.setattr(run_folder.shutil, "rmtree", _rmtree_by_path)
    assert run_folder._removed(str(folder / "zu")) is True and not (folder / "zu").exists() and locked == set()


def _rmtree_by_path(path, onexc) -> None:
    """``shutil.rmtree`` as it goes on Windows: by names, and every refusal handed to ``onexc``."""
    try:
        with os.scandir(path) as entries:
            found = [entry.path for entry in entries]
    except OSError as error:
        onexc(os.scandir, path, error)
        found = []
    for one in found:
        if os.path.isdir(one) and not os.path.islink(one):
            _rmtree_by_path(one, onexc)
        else:
            try:
                os.unlink(one)
            except OSError as error:
                onexc(os.unlink, one, error)
    try:
        os.rmdir(path)
    except OSError as error:
        onexc(os.rmdir, path, error)


def _refuses_once(action):
    tries = []

    def do(path, *more, **options):
        tries.append(path)
        if len(tries) == 1:
            raise PermissionError(5, "Access is denied")
        return action(path, *more, **options)
    return do


@pytest.mark.depsfree
def test_a_folder_somebody_deleted_is_made_again(folder):
    import shutil
    shutil.rmtree(folder.parent)
    assert run_folder.renew(str(folder), lambda: _make(folder)) is True and os.listdir(folder) == ["Temp"]


@pytest.mark.depsfree
def test_what_a_program_made_read_only_goes_too(folder):
    deep = folder / "zu" / "tief"
    deep.mkdir(parents=True)
    (deep / "fest.txt").write_text("x", encoding="utf-8")
    os.chmod(deep / "fest.txt", 0o400)
    os.chmod(folder / "zu", 0o500)
    os.chmod(deep, 0o500)
    assert _thrown_away(folder) == []


@pytest.mark.depsfree
def test_what_stays_is_named(folder, monkeypatch):
    remove = run_folder.shutil.rmtree
    monkeypatch.setattr(run_folder.shutil, "rmtree", lambda path, onexc: None)
    [left] = _thrown_away(folder)
    assert left.startswith("edubotics.code-") and len(left) == len("edubotics.code-") + 32
    monkeypatch.setattr(run_folder.shutil, "rmtree", remove)
    assert run_folder.throw_away(str(folder)) == [], "the next one tries again"


@pytest.mark.depsfree
def test_the_wait_for_what_is_held_is_bounded_and_what_can_be_deleted_is(folder, monkeypatch):
    (folder / "geht.txt").touch()

    def refused(_package):
        raise PermissionError(5, "Access is denied")
    monkeypatch.setattr(run_folder, "_move_away", refused)
    started = time.monotonic()
    with AskedToWait() as asked:
        assert run_folder.renew(str(folder), lambda: pytest.fail("made beside what is held"), 4) is False
    assert asked.waits == [Wait("sleep", run_folder.RENEW_PAUSE_S, False)] * 3
    assert time.monotonic() - started < 5.0 and not (folder / "geht.txt").exists()


@pytest.mark.depsfree
@pytest.mark.parametrize("folder, expected", [
    ("C:\\Users\\Jörg\\AC", "\\\\?\\C:\\Users\\Jörg\\AC"), ("\\\\?\\C:\\x", "\\\\?\\C:\\x")])
def test_a_folder_is_spelled_for_the_kernel(monkeypatch, folder, expected):
    import ntpath
    import types
    monkeypatch.setattr(run_folder, "sys", types.SimpleNamespace(platform="win32"))
    monkeypatch.setattr(run_folder, "os", types.SimpleNamespace(path=types.SimpleNamespace(abspath=ntpath.normpath)))
    assert run_folder.spelled(folder) == expected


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
@pytest.mark.parametrize("name", ["notiz.", "notiz ", "NUL", "con.txt", "o."])
def test_a_name_win32_cannot_spell_is_counted_and_deleted(folder, name):
    path = run_folder.spelled(str(folder)) + "\\" + name
    if name == "o.":
        os.mkdir(path)
        path += "\\x"
    with open(path, "wb") as file:
        file.write(b"x" * 300 * KIB)
    assert run_folder.bytes_below(str(folder), MANY) >= 300 * KIB
    assert _thrown_away(folder) == []


@pytest.mark.windows
def test_a_path_beyond_260_characters_is_counted_and_deleted(folder):
    deep = run_folder.spelled(str(folder)) + ("\\" + "l" * 100) * 4
    os.makedirs(deep)
    with open(deep + "\\x", "wb") as file:
        file.write(b"x" * 300 * KIB)
    assert run_folder.bytes_below(str(folder), MANY) >= 300 * KIB
    assert _thrown_away(folder) == []


@pytest.mark.windows
def test_a_stream_of_the_folder_itself_counts_and_is_gone(folder):
    for path in (folder, folder / "Temp"):
        with open(f"{path}:versteckt", "wb") as stream:
            stream.write(b"x" * 200 * KIB)
    assert run_folder.bytes_below(str(folder), MANY) == 400 * KIB
    assert _thrown_away(folder) == [] and run_folder.bytes_below(str(folder), MANY) == SMALLEST


def _list(path: Path, sddl: str) -> None:
    """Give one file or folder an access list, as a program can with its own."""
    import ctypes
    advapi32, made = ctypes.WinDLL("advapi32", use_last_error=True), ctypes.c_void_p()
    assert advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW(ctypes.c_wchar_p(sddl), 1, ctypes.byref(made), None)
    assert advapi32.SetFileSecurityW(ctypes.c_wchar_p(str(path)), 4, made), ctypes.get_last_error()


@pytest.mark.windows
def test_what_a_program_shut_everybody_out_of_goes_too(folder):
    """An access list that names nobody, on a folder two deep and on the file in it: the owner's right to write a new one is
    left (``win_acl.let_everybody_in``)."""
    deep = folder / "zu" / "tief"
    deep.mkdir(parents=True)
    (deep / "geheim.txt").write_text("x", encoding="utf-8")
    for path in (deep / "geheim.txt", deep, folder / "zu"):
        _list(path, "D:P")
    with pytest.raises(PermissionError):
        os.listdir(folder / "zu")
    assert _thrown_away(folder) == []


@pytest.mark.windows
def test_what_a_program_shut_its_owner_out_of_is_out_of_reach_and_named(folder, record_property):
    """The owner's right taken as well: only an administrator deletes it. It is moved away all the same, and the container's own
    folder is a new one."""
    (folder / "zu").mkdir()
    (folder / "zu" / "x").write_text("x", encoding="utf-8")
    for path in (folder / "zu", folder / "Temp", folder):
        _list(path, "D:P(D;;FA;;;OW)(D;;FA;;;WD)")
    left = _thrown_away(folder)
    record_property("still_on_the_disk", str(left))
    assert len(left) <= 1
