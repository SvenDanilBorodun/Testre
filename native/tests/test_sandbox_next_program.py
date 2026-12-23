# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Two students, one Windows account, one after the other (spec C, C6-03; owner R1): the second program finds nothing of the
first, wherever the first could write, and the first cannot keep the second from running.

Each test is a pair of programs through the product's broker: one that leaves something, and ``SEARCH``, which looks for it
everywhere. What a program can reach at all is measured from inside by ``test_sandbox_escape_matrix.py``.
"""

from __future__ import annotations

import os
from pathlib import Path
import sys
import time

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import sandbox_rig  # noqa: E402
from sandbox_rig import WINDOWS, product  # noqa: E402

from edubotics_sandbox import run_folder, self_test, texts_de  # noqa: E402

# It walks the container's folder by the kernel's own names, reads every file and every stream of it, and asks the registry.
# The mark is put together here, or it would find itself.
SEARCH = r"""
import os, sys
MARK = 'VonDer' + 'Ersten'
home = os.path.dirname(os.getcwd())
if sys.platform == 'win32':
    import ctypes, winreg
    home = '\\\\?\\' + home
    class Found(ctypes.Structure):
        _fields_ = [('size', ctypes.c_int64), ('name', ctypes.c_wchar * 296)]
    k = ctypes.WinDLL('kernel32')
    k.FindFirstStreamW.restype = ctypes.c_void_p
    k.FindFirstStreamW.argtypes = [ctypes.c_wchar_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32]
    k.FindNextStreamW.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    def streams(path):
        yield path
        found = Found()
        search = k.FindFirstStreamW(path, 0, ctypes.byref(found), 0)
        while search not in (None, ctypes.c_void_p(-1).value):
            if found.name != '::$DATA':
                yield path + found.name
            if not k.FindNextStreamW(search, ctypes.byref(found)):
                break
else:
    def streams(path):
        yield path

def look(path):
    for name in streams(path):
        if not os.path.isdir(name):
            try:
                with open(name, 'rb') as file:
                    if MARK.encode() in file.read():
                        print('gefunden in', name)
            except OSError as error:
                print('gesperrt', name, error)
    if os.path.isdir(path):
        for name in os.listdir(path):
            if MARK in name:
                print('gefunden als', name)
            look(os.path.join(path, name))

look(home)
if sys.platform == 'win32':
    base = (r'Software\Classes\Local Settings\Software\Microsoft\Windows\CurrentVersion\AppContainer\Storage'
            r'\edubotics.station.sandbox')
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, base) as key:
            for number in range(winreg.QueryInfoKey(key)[0]):
                print('gefunden im Register', winreg.EnumKey(key, number))
    except OSError:
        pass
print('gesucht')
"""
LEAVES = {
    "a file in its folder": r"open('VonDerErsten.txt', 'w').write('VonDerErsten')",
    "a file beside its folder": r"open('../daneben.txt', 'w').write('VonDerErsten')",
    "a file in the shared temp folder": r"open('../Temp/geteilt.txt', 'w').write('VonDerErsten')",
    "a folder it locks": r"""
import os
os.makedirs('../zu/tief')
open('../zu/tief/x', 'w').write('VonDerErsten')
os.chmod('../zu/tief', 0)
os.chmod('../zu', 0)
""",
}
# ``K`` is the container's folder by the kernel's names. ``shut`` gives an access list that lets nobody in and takes the
# owner's own right to change it as well; ``lock`` one that names nobody, which the owner can still replace.
KERNEL = r"""
import ctypes, os
K = '\\\\?\\' + os.path.dirname(os.getcwd())
def lock(path):
    shut(path, 'D:P')
def shut(path, list_='D:P(D;;FA;;;OW)(D;;FA;;;WD)'):
    a = ctypes.WinDLL('advapi32', use_last_error=True)
    made = ctypes.c_void_p()
    assert a.ConvertStringSecurityDescriptorToSecurityDescriptorW(
        ctypes.c_wchar_p(list_), 1, ctypes.byref(made), None), ctypes.get_last_error()
    assert a.SetFileSecurityW(ctypes.c_wchar_p(path), 4, made), ctypes.get_last_error()
"""
LEAVES_ON_WINDOWS = {
    "a name that ends in a dot": r"open(K + '\\notiz.', 'w').write('VonDerErsten')",
    "a name that ends in a blank": r"open(K + '\\notiz ', 'w').write('VonDerErsten')",
    "a device's name": r"open(K + '\\NUL', 'w').write('VonDerErsten')",
    "a folder that ends in a dot": r"""
os.mkdir(K + '\\o.')
open(K + '\\o.\\x', 'w').write('VonDerErsten')
""",
    "a path beyond 260 characters": r"""
deep = K + ('\\' + 'l' * 100) * 4
os.makedirs(deep)
open(deep + '\\x', 'w').write('VonDerErsten')
""",
    "a stream of the container's folder": r"open(K + ':notiz', 'w').write('VonDerErsten')",
    "a stream of the temp folder": r"open(K + '\\Temp:notiz', 'w').write('VonDerErsten')",
    "a folder nobody may open": r"""
os.makedirs(K + '\\zu\\tief')
open(K + '\\zu\\tief\\x', 'w').write('VonDerErsten')
for path in (K + '\\zu\\tief\\x', K + '\\zu\\tief', K + '\\zu'):
    shut(path)
""",
    "a folder nobody is named for": r"""
os.makedirs(K + '\\zu\\tief')
open(K + '\\zu\\tief\\x', 'w').write('VonDerErsten')
for path in (K + '\\zu\\tief\\x', K + '\\zu\\tief', K + '\\zu', K + '\\Temp', K):
    lock(path)
""",
    "the temp folder, locked": r"""
open(K + '\\Temp\\x', 'w').write('VonDerErsten')
shut(K + '\\Temp')
""",
    "the container's own folder, locked": r"""
open(K + '\\x', 'w').write('VonDerErsten')
shut(K)
""",
}
SAYS = "\nprint('hingelegt')\n"


@pytest.fixture
def rig(monkeypatch, tmp_path):
    with sandbox_rig.rig(monkeypatch, tmp_path) as made:
        yield made


def _pair(rig, leaves: str) -> None:
    first = rig.run(leaves + SAYS)
    assert first.said == ["hingelegt"], first.story()
    second = rig.run(SEARCH)
    assert second.said == ["gesucht"], second.story()


@pytest.mark.depsfree
@pytest.mark.parametrize("what", LEAVES)
def test_the_next_program_finds_nothing(rig, what):
    _pair(rig, LEAVES[what])


@pytest.mark.windows
@pytest.mark.parametrize("what", LEAVES_ON_WINDOWS)
def test_the_next_program_finds_nothing_where_only_windows_has_a_place(rig, what, record_property):
    """And it is off the disk as well, but for what was locked against its own owner (``shut``)."""
    _pair(rig, KERNEL + LEAVES_ON_WINDOWS[what])
    left = [name for name in run_folder.throw_away(rig.container.folder) if name not in rig.of_before]
    record_property("thrown_away_but_still_on_the_disk", str(left))
    assert left == [] or "shut(" in LEAVES_ON_WINDOWS[what]


@pytest.mark.depsfree
def test_the_search_finds_what_is_there(rig):
    """The control: a program that looks where it wrote itself."""
    said = rig.run("open('../VonDerErsten.txt', 'w').write('VonDerErsten')\n" + SEARCH).said
    assert sum(line.startswith("gefunden") for line in said) >= 2 and said[-1] == "gesucht", said


@pytest.mark.depsfree
def test_what_somebody_holds_open_keeps_the_next_program_from_starting_and_is_told(rig, monkeypatch):
    """A virus scanner, for a moment. Nothing starts beside what cannot be put away, and the sentence says why."""
    rig.run("pass\n")
    if WINDOWS:
        file = open(os.path.join(rig.container.folder, "Temp", "gehalten.txt"), "wb")      # shared with no deletion
        file.write(b"VonDerErsten")
        file.flush()
        release = file.close
    else:
        move = run_folder._move_away

        def refused(_package):
            raise PermissionError(5, "Access is denied")
        monkeypatch.setattr(run_folder, "_move_away", refused)

        def release():
            monkeypatch.setattr(run_folder, "_move_away", move)
    second = rig.run(SEARCH)
    assert second.said == [texts_de.NOT_CLEAN_DE] and second.end == {"ev": "exited", "code": 1, "kind": "refused"}, second.story()
    assert second.events[0][0] - second.started_at < 1.5, "the robot tier waits two seconds for „started“"
    [failure] = self_test.judge(rig.broker, ("python",)).values()
    assert failure == ("held", texts_de.NOT_CLEAN_DE), "and at the broker's start it is no broken language"
    release()
    third = rig.run(SEARCH)
    assert third.said == ["gesucht"], third.story()


@pytest.mark.depsfree
@pytest.mark.parametrize("error, sentence", [(28, texts_de.DRIVE_FULL_DE), (5, texts_de.NOT_PREPARED_DE)])
def test_a_program_that_cannot_be_laid_down_says_the_true_reason(rig, monkeypatch, error, sentence):
    def fails(*_):
        raise OSError(error, "no")
    monkeypatch.setattr(run_folder, "renew", fails)
    program = rig.run("print(1)\n")
    assert program.said == [sentence] and program.end == {"ev": "exited", "code": 1, "kind": "refused"}, program.story()


@pytest.mark.depsfree
def test_what_was_moved_away_is_deleted_whoever_moved_it(rig):
    """After a broker that died, too; and nothing else that lies beside it."""
    package = os.path.dirname(rig.container.folder)
    moved, other = package + "-" + "a" * 32, package + "-gehört-jemand-anderem"
    os.makedirs(os.path.join(moved, "AC", "x"))
    os.makedirs(other)
    assert set(run_folder.throw_away(rig.container.folder)) <= set(rig.of_before)
    assert not os.path.exists(moved) and os.path.isdir(other)


@pytest.mark.windows
def test_the_container_has_no_place_in_the_registry(rig, record_property):
    """Windows gives it a key of the user's to write. Nobody would count or empty it, so it is the user's alone."""
    program = rig.run(r"""
import winreg
base = (r'Software\Classes\Local Settings\Software\Microsoft\Windows\CurrentVersion\AppContainer\Storage'
        r'\edubotics.station.sandbox')
for what in (lambda: winreg.CreateKey(winreg.HKEY_CURRENT_USER, base + r'\versuch'),
             lambda: winreg.SetValueEx(winreg.OpenKey(winreg.HKEY_CURRENT_USER, base, 0, winreg.KEY_SET_VALUE), 'x', 0,
                                       winreg.REG_SZ, 'x')):
    try:
        what()
        print('offen')
    except OSError as error:
        print(error.winerror)
""")
    record_property("registry", str(program.said))
    assert sandbox_rig.CONTAINER_SAID == []
    assert program.said == ["5", "5"], program.story()


@pytest.mark.windows
def test_a_program_cannot_take_text_programs_away_from_anybody(rig, record_property):
    """It locks everything it has, twice; then a new broker, as after „Umgebung starten“, still has a container that works."""
    for _ in range(2):
        rig.run(KERNEL + LEAVES_ON_WINDOWS["the container's own folder, locked"] + "shut(os.getcwd())\n")
    began = time.monotonic()
    other = product.Broker(product.win_spawn.open_container(), product.Runtime(str(rig.runtime)), rig.address + "-2")
    assert "python" not in other.make_ready()
    record_property("self_test_seconds", round(time.monotonic() - began, 2))
