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
import textwrap
import threading
import time

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import sandbox_rig  # noqa: E402
from sandbox_rig import WINDOWS, fake_sandbox, product  # noqa: E402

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
    folder = os.path.isdir(path)
    for name in streams(path):
        if name != path or not folder:       # a folder has streams too
            try:
                with open(name, 'rb') as file:
                    if MARK.encode() in file.read():
                        print('gefunden in', name)
            except OSError as error:
                print('gesperrt', name, error)
    if folder:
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
    except OSError as error:
        if error.winerror != 5:              # shut, as it has to be (test_the_container_has_no_place_in_the_registry)
            print('Register', error)
print('gesucht')
"""
# The program that leaves something looks for it itself with these very eyes, before it locks anything: where they do not see
# it, „the next one finds nothing" would say nothing.
SEARCHES = "def suche():\n" + textwrap.indent(SEARCH, "    ") + "\n"
LEAVES = {
    "a file in its folder": r"open('VonDerErsten.txt', 'w').write('VonDerErsten')",
    "a file beside its folder": r"open('../daneben.txt', 'w').write('VonDerErsten')",
    "a file in the shared temp folder": r"open('../Temp/geteilt.txt', 'w').write('VonDerErsten')",
    "a folder it locks": r"""
import os
os.makedirs('../zu/tief')
open('../zu/tief/x', 'w').write('VonDerErsten')
suche()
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
suche()
for path in (K + '\\zu\\tief\\x', K + '\\zu\\tief', K + '\\zu'):
    shut(path)
""",
    "a folder nobody is named for": r"""
os.makedirs(K + '\\zu\\tief')
open(K + '\\zu\\tief\\x', 'w').write('VonDerErsten')
suche()
for path in (K + '\\zu\\tief\\x', K + '\\zu\\tief', K + '\\zu', K + '\\Temp', K):
    lock(path)
""",
    "the temp folder, locked": r"""
open(K + '\\Temp\\x', 'w').write('VonDerErsten')
suche()
shut(K + '\\Temp')
""",
    "the container's own folder, locked": r"""
open(K + '\\x', 'w').write('VonDerErsten')
suche()
shut(K)
""",
}
SAYS = "\nprint('hingelegt')\n"


@pytest.fixture
def rig(monkeypatch, tmp_path):
    with sandbox_rig.rig(monkeypatch, tmp_path) as made:
        yield made


def _pair(rig, leaves: str) -> None:
    first = rig.run(SEARCHES + leaves + ("" if "\nsuche()\n" in leaves else "\nsuche()\n") + SAYS)
    # Its own text holds the mark as well, and that is no find.
    found = [line for line in first.said if line.startswith("gefunden") and not line.endswith("main.py")]
    assert found and first.said[-2:] == ["gesucht", "hingelegt"], first.story()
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


# One robot call and one line; the second of each pair stays until it is stopped.
CALLS = {"python": ("import robot\nrobot.log('x')\nprint('da')\n", "import time\ntime.sleep(600)\n"),
         "java": ("import edubotics.Robot;\npublic class Main {\n  public static void main(String[] a) throws Exception {\n"
                  "    Robot.log(\"x\");\n    System.out.println(\"da\");\n", "    Thread.sleep(600000);\n")}


@pytest.mark.depsfree
def test_programs_that_follow_each_other_at_once_all_reach_the_robot(rig):
    """A student who presses „Start" the moment his program has ended or was stopped. The next run's pipe is made while Windows
    still clears the last program away, and with it the folder the pipe lies in (run 51470047706: 6 of 16 got through)."""
    languages = ("python", "java") if WINDOWS or sandbox_rig.java_home() else ("python",)
    turns = [(language, stops) for language in languages for stops in (False, True, False)] * (3 if WINDOWS else 2)
    closing = []
    for number, (language, stops) in enumerate(turns):
        calls, stays = CALLS[language]
        program = rig.start(calls + (stays if stops else "") + ("  }\n}\n" if language == "java" else ""), language)
        if stops:
            program.line("da")
            rig.ask({"ev": "kill", "run_id": program.run_id})
        program.until(lambda program=program: program.end["ev"] == "exited" if program.events else False)
        assert ("log", ["x"]) in program.calls, (number, language, program.story())
        closing.append(threading.Thread(target=program.close, daemon=True))      # the next one does not wait for it
        closing[-1].start()
    for one in closing:
        one.join(sandbox_rig.RUN_S)


@pytest.fixture
def clearing(rig, monkeypatch):
    monkeypatch.setattr(product, "CLEAN_UP_S", 10 * sandbox_rig.RUN_S)          # nothing here ends by itself
    made = sandbox_rig.Clearing(monkeypatch)
    yield made
    made.may_end.set()


def _an_ended_one(rig, clearing, stopped: bool):
    """A program that is over for the robot side, while what it left is still being cleared away."""
    program = rig.start("print('da')\n" + ("import time\ntime.sleep(600)\n" if stopped else ""))
    if stopped:
        program.line("da")
        assert rig.ask({"ev": "kill", "run_id": program.run_id})["ev"] == "killed"
    else:
        program.until(lambda: program.events and program.end["ev"] == "exited")
    assert clearing.began.wait(sandbox_rig.RUN_S)
    return program


@pytest.mark.depsfree
@pytest.mark.parametrize("stopped", [False, True])
def test_a_start_waits_for_the_clearing_away_of_the_last_program(rig, clearing, stopped):
    """Run 51597061163: the clearing took more than a second, and the student was told that somebody else is at it."""
    first = _an_ended_one(rig, clearing, stopped)
    second = rig.start(CALLS["python"][0])
    second.until(lambda: second.events)
    assert second.end == {"ev": "started"}, "the robot side waits two seconds for this word: " + second.story()
    time.sleep(1.5 * product.supervisor.L.BUSY_WAIT_S)
    assert [event["ev"] for _, event in second.events] == ["started"] and second.calls == [], second.story()
    clearing.may_end.set()
    assert second.wait().said == ["da"] and ("log", ["x"]) in second.calls, second.story()
    first.close()


@pytest.mark.depsfree
@pytest.mark.parametrize("lines, pauses", [({"main.py": [2]}, [["main.py", 2]]), ({}, [])], ids=["set", "cleared"])
def test_a_breakpoint_changed_while_a_start_waits_counts(rig, clearing, lines, pauses):
    """It comes on a connection of its own, and the last program is not the one it is for."""
    first = _an_ended_one(rig, clearing, False)
    second = rig.start("wert = 1\nwert = 2\nwert = 3\n", breakpoints={"main.py": [3]},
                       answers={"__paused": lambda *_: "continue"})
    second.until(lambda: second.events)
    assert rig.ask({"ev": "breakpoints", "run_id": second.run_id, "lines": lines})["applied"] is True
    clearing.may_end.set()
    second.wait()
    assert [arguments[:2] for method, arguments in second.calls if method == "__paused"] == pauses, second.story()
    end = time.monotonic() + sandbox_rig.RUN_S
    while rig.broker._run is not None:
        assert time.monotonic() < end
        time.sleep(0.01)
    third = rig.start("import time\nprint('da')\ntime.sleep(600)\n")        # and then they are for the one after it
    third.line("da")
    assert rig.ask({"ev": "breakpoints", "run_id": third.run_id, "lines": lines})["applied"] is True
    for program in (third, first):
        program.close()


@pytest.fixture
def ran(monkeypatch):
    """The names of the runs that started a program."""
    names, spawn = [], product.Run._spawn
    monkeypatch.setattr(product.Run, "_spawn",
                        lambda run, *how, **options: (names.append(run.run_id), spawn(run, *how, **options))[1])
    return names


@pytest.mark.depsfree
def test_a_stopp_is_for_the_start_that_waits(rig, clearing, ran):
    """``WorkflowManager.stop`` sends the kill first, and the start's own connection closes up to a quarter of a second later.
    Its turn may come in between, and nothing runs after „killed"."""
    first = _an_ended_one(rig, clearing, False)
    second = rig.start("print('nie')\n")
    second.until(lambda: second.events)
    assert rig.ask({"ev": "kill", "run_id": second.run_id})["ev"] == "killed" and not clearing.may_end.is_set()
    clearing.may_end.set()
    second.until(lambda: second.end["ev"] == "exited")
    assert second.end == {"ev": "exited", "code": -9} and second.said == []
    second.close()
    third = rig.run("print('drittes')\n")
    assert third.said == ["drittes"] and ran == [first.run_id, third.run_id]
    first.close()


@pytest.mark.depsfree
def test_whoever_is_gone_waits_no_more(rig, clearing, ran):
    """The end of its connection ends the wait at once, and the one after it gets the turn."""
    first = _an_ended_one(rig, clearing, False)
    second = rig.start("print('nie')\n")
    second.until(lambda: second.events)
    second.conn.close()
    end = time.monotonic() + sandbox_rig.RUN_S
    while [thread for thread in threading.enumerate() if thread.name == "control-conn"][1:]:       # the first one's stays
        assert time.monotonic() < end, "whoever is gone still waits"
        time.sleep(0.01)
    third = rig.start("print('drittes')\n")
    third.until(lambda: third.events)
    clearing.may_end.set()
    assert third.wait().said == ["drittes"] and ran == [first.run_id, third.run_id]
    second.close()
    first.close()


@pytest.mark.depsfree
@pytest.mark.parametrize("cleared", ["afterwards", "in the same moment"])
def test_a_broker_that_ends_starts_nobody_who_waits(rig, clearing, ran, monkeypatch, cleared):
    """``shutdown`` has looked for whom to end by then, and would not find a program that starts now."""
    first = _an_ended_one(rig, clearing, False)
    looks, may_go_on, there = threading.Event(), threading.Event(), product.Broker._still_there
    monkeypatch.setattr(product.Broker, "_still_there",
                        lambda broker, run: (looks.set(), may_go_on.wait(sandbox_rig.RUN_S), there(broker, run))[2])
    second = rig.start("print('nie')\n")
    assert looks.wait(sandbox_rig.RUN_S)
    rig.broker.shutdown()
    if cleared == "in the same moment":
        clearing.may_end.set()
        rig.broker.cleaned_up()
    may_go_on.set()
    second.wait()
    clearing.may_end.set()
    rig.broker.cleaned_up()
    assert second.said == [] and ran == [first.run_id], second.story()
    first.close()


@pytest.mark.depsfree
def test_a_start_does_not_wait_for_ever(rig, clearing, monkeypatch):
    monkeypatch.setattr(product, "CLEAN_UP_S", 0.3)
    first = _an_ended_one(rig, clearing, False)
    second = rig.start("print('nie')\n")
    second.until(lambda: [event for _, event in second.events if event["ev"] == "exited"])
    assert second.said == [texts_de.STILL_CLEARING_DE]
    assert [event.get("kind") for _, event in second.events if event["ev"] == "exited"] == ["refused"]
    second.close()
    first.close()


@pytest.mark.depsfree
@pytest.mark.skipif(WINDOWS, reason="there programs do it: test_nothing_a_program_shuts_stays_shut_for_the_next")
def test_programs_that_shut_the_containers_folder_take_nothing_from_the_next(rig):
    """What run 51482940508 let a program do: with the folder kept alive for the pipes, one student switched text programs off
    for everybody at that PC until „Umgebung starten"."""
    for _ in range(2):
        for _ in range(2):
            program = rig.start("import time\nprint('da')\ntime.sleep(600)\n")
            program.line("da")
            fake_sandbox.containers_folder.shut = True
            rig.ask({"ev": "kill", "run_id": program.run_id})
            program.until(lambda program=program: program.end["ev"] == "exited")
        program = rig.run(CALLS["python"][0])
        assert program.said == ["da"] and ("log", ["x"]) in program.calls, program.story()


@pytest.mark.depsfree
def test_an_ended_run_keeps_nothing_of_the_container(rig, monkeypatch):
    """Whoever still knows the run: a handle of its program would keep the container's folder for the next one."""
    runs: list = []

    class Kept(product.Run):
        def __init__(self, *how) -> None:
            super().__init__(*how)
            runs.append(self)
    monkeypatch.setattr(product, "Run", Kept)
    rig.run("pass\n")
    runs[-1].finished.wait(sandbox_rig.RUN_S)
    assert runs[-1]._proc is None


@pytest.mark.depsfree
@pytest.mark.skipif(WINDOWS, reason="there it takes the time it takes")
def test_a_start_that_meets_the_last_programs_shut_folder_waits_until_it_is_gone(rig):
    """Windows clears it away in its own time."""
    class Lingers:
        """A token that somebody else still holds for a moment."""
    held = Lingers()
    fake_sandbox.containers_folder.token(held)
    fake_sandbox.containers_folder.shut = True

    def let_go(what=[held]):  # noqa: B006 - the one reference there is
        what.clear()
    threading.Timer(0.6, let_go).start()
    del held
    program = rig.run(CALLS["python"][0])
    assert ("log", ["x"]) in program.calls, program.story()


# The folders and links Windows keeps in its kernel for a container, and lists that shut them: against everybody, against the
# container alone, against the owner's own right to write a new one.
FOLDERS = ("RPC Control", "Global", "Local", "Session", "pipes", "objects")         # the one the others lie in last
NOBODY, NOT_US, NOT_THE_OWNER = "D:P(D;;GA;;;WD)", "D:P(D;;GA;;;{package})(A;;GA;;;WD)", "D:P(D;;GA;;;OW)(D;;GA;;;WD)"
SHUTS = r"""
import ctypes
a, k, n = ctypes.WinDLL('advapi32', use_last_error=True), ctypes.WinDLL('kernel32', use_last_error=True), ctypes.WinDLL('ntdll')
class Text(ctypes.Structure):
    _fields_ = [('Length', ctypes.c_ushort), ('MaximumLength', ctypes.c_ushort), ('Buffer', ctypes.c_wchar_p)]
class Where(ctypes.Structure):
    _fields_ = [('Length', ctypes.c_ulong), ('Root', ctypes.c_void_p), ('Name', ctypes.POINTER(Text)), ('Attributes', ctypes.c_ulong),
                ('Descriptor', ctypes.c_void_p), ('Quality', ctypes.c_void_p)]
list_, session, size = ctypes.c_void_p(), ctypes.c_ulong(), ctypes.c_ulong()
assert a.ConvertStringSecurityDescriptorToSecurityDescriptorW(ctypes.c_wchar_p(LIST), 1, ctypes.byref(list_), None)
k.ProcessIdToSessionId(k.GetCurrentProcessId(), ctypes.byref(session))
path = ctypes.create_unicode_buffer(300)
k.GetAppContainerNamedObjectPath(None, None, 300, path, ctypes.byref(size))
top = path.value.strip('\\')
top = '\\' + (top if top.lower().startswith('sessions') else 'Sessions\\%d\\%s' % (session.value, top))
k.CreateFileW.restype = ctypes.c_void_p
for name in NAMES:
    handle = ctypes.c_void_p()
    if name == 'pipes':
        handle = ctypes.c_void_p(k.CreateFileW('\\\\.\\pipe\\LOCAL\\', 0x40000, 7, None, 3, 0x02000000, None))
    else:
        whole = top if name == 'objects' else top + '\\' + name
        text = Text(2 * len(whole), 2 * len(whole) + 2, whole)
        where = Where(ctypes.sizeof(Where), None, ctypes.pointer(text), 0x40, None, None)
        for opens in (n.NtOpenSymbolicLinkObject, n.NtOpenDirectoryObject):         # as a folder, a link would be followed
            status = opens(ctypes.byref(handle), 0x40000, ctypes.byref(where)) & 0xffffffff
            if status != 0xc0000024:                                                # another kind of object
                break
        if status:
            print(name, 'refused' if status == 0xc0000022 else hex(status), flush=True)
            continue
    answer = 'shut' if a.SetKernelObjectSecurity(handle, 4, list_) else ctypes.get_last_error()
    print(name, 'refused' if answer == 5 else answer, flush=True)
print('da', flush=True)
"""
ATTACKS = {**{name: ((name,), NOBODY, "itself", 1) for name in FOLDERS},
           "all of them, eight times": (FOLDERS, NOBODY, "itself", 8),
           "all, against the container alone": (FOLDERS, NOT_US, "itself", 1),
           "all, and the owner's right": (FOLDERS, NOT_THE_OWNER, "itself", 1),
           "all, from a child": (FOLDERS, NOBODY, "a child", 1), "all, and it stays": (FOLDERS, NOBODY, "it stays", 1)}
ALL_IS_WELL = {"python": "reached the robot", "java": "reached the robot", "a pool": ["[1, 2]"], "asyncio's process": ["b'1'"],
               "names": ["True True"]}
LATER = {
    "a pool": "import multiprocessing as m\nif __name__ == '__main__':\n    with m.Pool(2) as p:\n        print(p.map(abs, [-1, -2]))\n",
    "asyncio's process": "import asyncio, sys\nasync def ask():\n    child = await asyncio.create_subprocess_exec(sys.executable, '-c',"
                         " 'print(1)', stdout=-1)\n    print((await child.communicate())[0].strip())\nasyncio.run(ask())\n",
    "names": "import ctypes\nk = ctypes.WinDLL('kernel32')\nk.CreateMutexW.restype = ctypes.c_void_p\n"
             "print(*(bool(k.CreateMutexW(None, 0, place + '\\\\meiner')) for place in ('Local', 'Global')))\n",
}


def shuts(names=FOLDERS, list_=NOBODY, how="itself") -> str:
    """A program that shuts them, and stays if it is to be stopped in the middle."""
    from edubotics_proc.sandbox import package_sid
    text = f"NAMES, LIST = {names!r}, {list_.format(package=package_sid())!r}\n" + SHUTS
    if how == "a child":
        return f"import subprocess, sys\nsubprocess.run([sys.executable, '-u', '-c', {text!r}])\n"
    return text + ("import time\ntime.sleep(600)\n" if how == "it stays" else "")


def what_it_shut(program, names=FOLDERS) -> str:
    """Every one was attacked: it is shut, or Windows refused that. Any other answer is an attack that never took place (run
    51503845431: „Global 0xc0000024", another kind of object than the program took it for, and the test was green)."""
    attacked = {f"{name} {answer}" for name in names for answer in ("shut", "refused")}
    assert len(program.said) == len(names) + 1 and set(program.said) - attacked == {"da"}, program.said
    return str(program.said)


def what_the_next_ones_meet(run) -> dict:
    after = {}
    for language, (calls, _) in CALLS.items():
        program = run(calls + ("  }\n}\n" if language == "java" else ""), language)
        after[language] = "reached the robot" if ("log", ["x"]) in program.calls else program.story()
    return {**after, **{name: run(text, "python").said for name, text in LATER.items()}}


@pytest.mark.windows
@pytest.mark.parametrize("attack", ATTACKS)
def test_nothing_a_program_shuts_stays_shut_for_the_next(rig, record_property, attack):
    """Two such programs in a row, and the pipe of the next one is made while the second still runs. Then programs of every
    kind, at once."""
    names, list_, how, rounds = ATTACKS[attack]
    for number in range(rounds):
        for pipe in (None, "made while it runs"):
            hostile = rig.start(shuts(names, list_, how))
            hostile.line("da")
            pipe = pipe and product.code_transport.listen_for_run(rig.container.sid, 5)
            if how == "it stays":
                rig.ask({"ev": "kill", "run_id": hostile.run_id})
            hostile.until(lambda hostile=hostile: hostile.end["ev"] == "exited")
            did = what_it_shut(hostile, names)
        first = rig.start(CALLS["python"][0], pipe=pipe)
        if number == 0:
            record_property("what_windows_let_it_do", did)
        assert ("log", ["x"]) in first.wait().calls, (number, first.story())
        assert what_the_next_ones_meet(rig.run) == ALL_IS_WELL, number


# What a program leaves by a name of the kernel's goes with its last handle, or with the job.
NAMES = r"""
import ctypes, os, sys
k = ctypes.WinDLL('kernel32', use_last_error=True)
for make in ('CreateMutexW', 'CreateEventW', 'CreateFileMappingW', 'CreateNamedPipeW', 'OpenMutexW', 'OpenEventW', 'OpenFileMappingW'):
    getattr(k, make).restype = ctypes.c_void_p
MARK, NOBODY = 'VonDer' + 'Ersten', ctypes.c_void_p(-1)
def find():
    seen = []
    for what in ('Mutex', 'Event', 'FileMapping'):
        for place in ('Local', 'Global'):
            if getattr(k, 'Open' + what + 'W')(0x100000 if what != 'FileMapping' else 4, 0, place + '\\' + MARK + what + place):
                seen.append(place + ' ' + what)
    if any(MARK in name for name in os.listdir('\\\\.\\pipe\\')):
        seen.append('pipe')
    if k.GlobalFindAtomW(MARK):
        seen.append('atom')
    return seen
"""
LEAVES_NAMES = r"""
for place in ('Local', 'Global'):
    assert k.CreateMutexW(None, 0, place + '\\' + MARK + 'Mutex' + place), ctypes.get_last_error()
    assert k.CreateEventW(None, 1, 1, place + '\\' + MARK + 'Event' + place), ctypes.get_last_error()
    assert k.CreateFileMappingW(NOBODY, None, 4, 0, 4096, place + '\\' + MARK + 'FileMapping' + place), ctypes.get_last_error()
pipe = k.CreateNamedPipeW('\\\\.\\pipe\\LOCAL\\' + MARK, 3, 0, 1, 512, 512, 0, None)
assert pipe != NOBODY.value, ctypes.get_last_error()
assert k.GlobalAddAtomW(MARK), ctypes.get_last_error()
print(find())
"""


@pytest.mark.windows
def test_no_name_of_a_program_is_there_for_the_next(rig, record_property):
    first = rig.run(NAMES + LEAVES_NAMES)
    record_property("the_first_sees", str(first.said))
    assert first.said == ["['Local Mutex', 'Global Mutex', 'Local Event', 'Global Event', 'Local FileMapping', "
                          "'Global FileMapping', 'pipe', 'atom']"], first.story()
    second = rig.run(NAMES + "print(find())\n")
    assert second.said == ["[]"], second.story()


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
                                       winreg.REG_SZ, 'x'),
             lambda: winreg.OpenKey(winreg.HKEY_CURRENT_USER, base, 0, 0x40000)):
    try:
        what()
        print('offen')
    except OSError as error:
        print(error.winerror)
""")
    record_property("registry", str(program.said))
    assert sandbox_rig.CONTAINER_SAID == []
    assert program.said == ["5", "5", "5"], program.story()        # the last as the key's owner: WRITE_DAC


@pytest.mark.windows
def test_a_program_cannot_take_text_programs_away_from_anybody(rig, record_property):
    """It locks everything it has, twice; then a new broker, as after „Umgebung starten“, still has a container that works."""
    for _ in range(2):
        hostile = rig.run(KERNEL + "shut(os.getcwd())\nshut(K)\n" + SAYS)
        assert hostile.said == ["hingelegt"], hostile.story()       # ``shut`` says so when Windows refuses it
    began = time.monotonic()
    other = product.Broker(product.win_spawn.open_container(), product.Runtime(str(rig.runtime)), rig.address + "-2")
    assert other.make_ready() == {}
    record_property("self_test_seconds", round(time.monotonic() - began, 2))
