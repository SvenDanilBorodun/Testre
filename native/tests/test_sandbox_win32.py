# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""How the sandbox speaks to Windows (spec C, C6-03): the layout of what it hands over, the order of the calls, and that a
start that fails at any of them leaves nothing open. Windows itself is a record of calls here; what it does with them is
``test_sandbox_windows.py``'s."""

from __future__ import annotations

import contextlib
import ctypes
import gc
from pathlib import Path
import sys
import threading
import time
import types

import pytest

REPO = Path(__file__).resolve().parents[2]
for _root in ("native/sandbox", "native/engine"):
    sys.path.insert(0, str(REPO / _root))
from edubotics_sandbox import win_acl, win_api, win_limits, win_spawn  # noqa: E402

pytestmark = pytest.mark.depsfree
SID = "S-1-15-2-1-2-3-4-5-6-7"
CONTAINER = win_spawn.Container(SID, "C:\\AC")


def test_the_structures_have_the_sdks_x64_layout():
    sizes = {win_api.SecurityCapabilities: 24, win_api.StartupInfoEx: 112, win_api.ProcessInformation: 24,
             win_api.CompletionPort: 16, win_api.CpuRate: 8, win_api.JobAccounting: 96, win_api.ExplicitAccess: 48, win_api.StreamData: 600,
             win_api.AppMemory: 32}
    assert {kind: ctypes.sizeof(kind) for kind in sizes} == sizes
    offsets = {(win_api.StartupInfoEx, "dwFlags"): 60, (win_api.StartupInfoEx, "hStdInput"): 80,
               (win_api.StartupInfoEx, "lpAttributeList"): 104, (win_api.SecurityCapabilities, "CapabilityCount"): 16,
               (win_api.ExplicitAccess, "pMultipleTrustee"): 16, (win_api.ExplicitAccess, "TrusteeForm"): 28,
               (win_api.ExplicitAccess, "ptstrName"): 40, (win_api.StreamData, "cStreamName"): 8}
    assert {(kind, name): getattr(kind, name).offset for kind, name in offsets} == offsets


@pytest.mark.parametrize("result, winerror", [(-2147024891, 5), (-2147024713, 183), (-2147467263, -2147467263)])
def test_a_failed_hresult_is_an_oserror(monkeypatch, result, winerror):
    """0x80070005 is Win32's 5; 0x80004001 is nobody's Win32 error, and an ``OSError`` takes no number that large."""
    monkeypatch.setattr(ctypes, "WinError", lambda code, text: OSError(code, text), raising=False)
    win_api.check_hresult(0, "x")
    with pytest.raises(OSError) as raised:
        win_api.check_hresult(result, "CreateAppContainerProfile")
    assert raised.value.errno == winerror


class Windows:
    """The calls of one start: every handle it gives out, every one it gets back; ``fail`` names the call that fails."""

    WAIT_TIMEOUT, INFINITE, NULL, OPEN_EXISTING, GENERIC_READ, GENERIC_WRITE = 0x102, 0xFFFFFFFF, 0, 3, 1 << 31, 1 << 30

    def __init__(self, fail=None) -> None:
        self.fail, self.calls, self.open, self.files, self.next = fail, [], set(), [], 0x100
        self.inheritable: set = set()
        self.lists = self.sids = 0

    def _handle(self) -> int:
        self.next += 4
        self.open.add(self.next)
        return self.next

    def _say(self, name, *details) -> int:
        self.calls.append((name, *details))
        return 0 if self.fail == name else 1

    # _winapi, msvcrt, os
    def CreatePipe(self, _attributes, _size):
        if not self._say("CreatePipe"):
            raise OSError("CreatePipe")
        return self._handle(), self._handle()

    def CreateFile(self, name, *_rest):
        if not self._say("CreateFile", name):
            raise OSError("CreateFile")
        return self._handle()

    def CloseHandle(self, handle):
        assert handle in self.open, f"{handle:#x} is closed twice or was never open"
        self.open.discard(handle)

    def open_osfhandle(self, handle, _flags):
        self.open.discard(handle)            # the file has it now
        file = types.SimpleNamespace(handle=handle, closed=False)
        file.close = lambda: setattr(file, "closed", True)
        self.files.append(file)
        return file

    def set_handle_inheritable(self, handle, wanted):
        assert handle in self.open
        self._say("inheritable", handle, wanted)
        (self.inheritable.add if wanted else self.inheritable.discard)(handle)

    # kernel32 and advapi32
    def ConvertStringSidToSidW(self, text, out):
        self.sids += 1
        out._obj.value = 0x5151
        return self._say("ConvertStringSidToSidW", text)

    def LocalFree(self, address):
        self.sids -= 1

    def InitializeProcThreadAttributeList(self, block, count, _flags, size):
        if block is None:
            size._obj.value = 200
            return 0                         # as Windows does: ERROR_INSUFFICIENT_BUFFER, the size filled in
        if self._say("InitializeProcThreadAttributeList", count):
            self.lists += 1
            return 1
        return 0

    def UpdateProcThreadAttribute(self, _block, _flags, attribute, value, size, _previous, _returned):
        found = value._obj
        seen = {0x20009: lambda: (found.AppContainerSid, found.Capabilities, found.CapabilityCount),
                0x20002: lambda: tuple(found), 0x2000D: lambda: tuple(found)}[attribute]()
        assert size == ctypes.sizeof(found)
        self.kept = [*getattr(self, "kept", []), found]
        return self._say(f"attribute {attribute:#x}", seen)

    def DeleteProcThreadAttributeList(self, _block):
        self.lists -= 1

    def CreateProcessW(self, program, command, _process, _thread, inherit, flags, environment, folder, startup, started):
        info = startup._obj
        self.inherited = set(self.inheritable)
        said = self._say("CreateProcessW", program, command.value, inherit, flags, environment[:], folder,
                         (info.cb, info.dwFlags, info.hStdInput, info.hStdOutput, info.hStdError))
        if said:
            started._obj.hProcess, started._obj.hThread, started._obj.dwProcessId = self._handle(), self._handle(), 4711
        return said


@pytest.fixture
def windows(monkeypatch):
    def install(fail=None):
        fake = Windows(fail)
        monkeypatch.setattr(win_spawn, "_winapi", fake, raising=False)
        monkeypatch.setattr(win_spawn, "msvcrt", fake, raising=False)
        monkeypatch.setattr(win_spawn, "api", lambda: fake)
        monkeypatch.setattr(win_api, "api", lambda: fake)
        monkeypatch.setattr(win_spawn, "open", lambda file, *_a, **_k: file, raising=False)
        monkeypatch.setattr(win_spawn, "os", types.SimpleNamespace(
            set_handle_inheritable=fake.set_handle_inheritable, O_RDONLY=0))
        monkeypatch.setattr(ctypes, "get_last_error", lambda: 5, raising=False)
        monkeypatch.setattr(ctypes, "WinError", lambda code, text: OSError(code, text), raising=False)
        return fake
    return install


def _start(**more):
    return win_spawn.spawn(["C:\\app\\python.exe", "-c", "a b"], container=CONTAINER, job=types.SimpleNamespace(handle=0x90),
                           cwd="C:\\AC\\1", env={"b": "2", "A": "1"}, **more)


def test_a_start_is_contained_in_the_job_and_inherits_four_handles(windows):
    fake = windows()
    fake.open.add(0x44)
    program = _start(inherit=(0x44,))
    calls = dict((call[0], call[1:]) for call in fake.calls)
    out, err, nothing = 0x108, 0x110, 0x114      # the second end of each pipe; NUL
    assert calls["CreateFile"] == ("NUL",)
    assert calls["attribute 0x20009"] == ((0x5151, None, 0),), "the container's SID and no capability"
    assert calls["attribute 0x20002"] == ((nothing, out, err, 0x44),), "the handles it inherits"
    assert calls["attribute 0x2000d"] == ((0x90,),), "its job, from its creation"
    assert calls["ConvertStringSidToSidW"] == (SID,)
    name, command, inherit, flags, environment, folder, startup = calls["CreateProcessW"]
    assert (name, command, folder) == ("C:\\app\\python.exe", 'C:\\app\\python.exe -c "a b"', "C:\\AC\\1")
    assert inherit is True and flags == 0x00080000 | 0x00000400 | 0x08000000
    assert environment == "A=1\0b=2\0\0", "sorted without regard to case, ended by an empty one"
    assert startup == (112, 0x100, nothing, out, err)
    assert fake.inherited == {nothing, out, err, 0x44} and fake.inheritable == set(), "inheritable for the start only"
    assert fake.open == {0x44, program._process} and fake.lists == fake.sids == 0
    assert program.pid == 4711 and [file.handle for file in fake.files] == [0x104, 0x10C]
    assert (program.stdout, program.stderr) == tuple(fake.files) and not any(file.closed for file in fake.files)


def test_one_pipe_for_both_outputs(windows):
    fake = windows()
    program = _start(stderr_to_stdout=True)
    startup = next(call for call in fake.calls if call[0] == "CreateProcessW")[-1]
    assert startup == (112, 0x100, 0x10C, 0x108, 0x108) and program.stderr is None
    assert dict((call[0], call[1:]) for call in fake.calls)["attribute 0x20002"] == ((0x10C, 0x108),), "each handle once"


@pytest.mark.parametrize("fail", ["CreatePipe", "CreateFile", "ConvertStringSidToSidW", "InitializeProcThreadAttributeList",
                                  "attribute 0x20009", "attribute 0x20002", "attribute 0x2000d", "CreateProcessW"])
def test_a_start_that_fails_anywhere_leaves_nothing_open(windows, fail):
    fake = windows(fail)
    with pytest.raises(OSError):
        _start()
    assert fake.open == set() and fake.inheritable == set() and fake.lists == 0
    assert all(file.closed for file in fake.files)


@pytest.mark.parametrize("entry", [{"": "x"}, {"A=B": "x"}, {"A": "x\0y"}])
def test_an_environment_entry_that_is_none_is_refused(entry):
    with pytest.raises(ValueError):
        win_spawn.environment_block(entry)


class JobWindows:
    def __init__(self, fail=None) -> None:
        self.fail, self.calls, self.closed = fail, [], []

    def SetInformationJobObject(self, job, kind, value, size):
        found = value._obj
        assert size == ctypes.sizeof(found) and job == 0x50
        self.calls.append((kind, found))
        return 0 if self.fail == kind else 1

    def CreateIoCompletionPort(self, file, existing, key, threads):
        assert (file, existing, key, threads) == (-1, None, 0, 1)
        return 0 if self.fail == "port" else 0x60

    def CloseHandle(self, handle):
        self.closed.append(handle)


@pytest.fixture
def job_windows(monkeypatch):
    def install(fail=None):
        fake = JobWindows(fail)
        monkeypatch.setattr(win_spawn, "api", lambda: fake)
        monkeypatch.setattr(win_spawn.jobs, "new_job", lambda: 0x50)
        monkeypatch.setattr(ctypes, "get_last_error", lambda: 5, raising=False)
        monkeypatch.setattr(ctypes, "WinError", lambda code, text: OSError(code, text), raising=False)
        return fake
    return install


def test_a_job_has_every_limit_before_it_has_a_program(job_windows):
    fake = job_windows()
    win_spawn.Job(win_limits.Limits(memory=512, processes=32, cpu_rate=1250))
    (limits_kind, limits), (ui_kind, ui), (cpu_kind, cpu), (port_kind, port) = fake.calls
    assert (limits_kind, ui_kind, cpu_kind, port_kind) == (9, 4, 15, 7)
    basic = limits.BasicLimitInformation
    assert (basic.LimitFlags, basic.ActiveProcessLimit, basic.PriorityClass, limits.JobMemoryLimit) == (
        win_limits.LIMIT_FLAGS, 32, 0x4000, 512)
    assert ui.value == 0xFF and (cpu.ControlFlags, cpu.CpuRate) == (5, 1250) and port.CompletionPort == 0x60


@pytest.mark.parametrize("fail", [9, 4, 15, "port", 7])
def test_a_job_that_misses_one_limit_is_no_job(job_windows, fail):
    fake = job_windows(fail)
    with pytest.raises(OSError):
        win_spawn.Job(win_limits.limits("python", 4))
    assert fake.closed == ([0x50, 0x60] if fail == 7 else [0x50])


def test_a_job_is_asked_how_it_stands(job_windows):
    fake = job_windows()

    def query(job, kind, value, size, returned):
        found = value._obj
        assert job == 0x50 and size == ctypes.sizeof(found) and returned is None
        assert kind == 8
        found.TotalProcesses, found.ActiveProcesses, found.TotalTerminatedProcesses = 40, 32, 3
        found.IoInfo.WriteTransferCount, found.IoInfo.ReadTransferCount = 4711, 1
        return 1
    fake.QueryInformationJobObject = query
    job = win_spawn.Job(win_limits.Limits(memory=512, processes=32, cpu_rate=1250))
    assert job.standing() == win_spawn.Standing(turned_away=3, written=4711)


def test_the_broker_steps_behind_the_engine(monkeypatch):
    calls = []
    fake = types.SimpleNamespace(GetCurrentProcess=lambda: 0x99,
                                 SetPriorityClass=lambda process, kind: calls.append((process, kind)) or 1)
    monkeypatch.setattr(win_spawn, "api", lambda: fake)
    win_spawn.step_back()
    assert calls == [(0x99, 0x4000)]


def test_the_exit_code_is_the_programs(monkeypatch):
    codes = {0: 0, 3: 3, 0xFFFFFFFF: -1, 0xC0000005: -1073741819}
    for given, read in codes.items():
        fake = types.SimpleNamespace(CloseHandle=lambda handle: None, INFINITE=1, WAIT_TIMEOUT=258,
                                     WaitForSingleObject=lambda handle, ms: 0, GetExitCodeProcess=lambda handle: given)
        monkeypatch.setattr(win_spawn, "_winapi", fake, raising=False)
        assert win_spawn.Contained(["x"], 1, 2, None, None).wait() == read


@pytest.fixture
def a_program(monkeypatch):
    closed: list = []
    fake = types.SimpleNamespace(CloseHandle=closed.append, INFINITE=1, WAIT_TIMEOUT=258,
                                 WaitForSingleObject=lambda handle, ms: 0, GetExitCodeProcess=lambda handle: 0)
    monkeypatch.setattr(win_spawn, "_winapi", fake, raising=False)
    return closed


def test_the_programs_handle_is_closed_once_nobody_asks_for_it(a_program):
    program = win_spawn.Contained(["x"], 0x51, 2, None, None)
    assert program.wait() == 0 and a_program == []
    del program
    gc.collect()
    assert a_program == [0x51]


@pytest.mark.parametrize("answers, runs, found", [(1, True, 700), (0, False, 0), (0, True, OSError)],
                         ids=["it says", "it ended meanwhile", "it runs and nobody can say"])
def test_the_shared_memory_of_a_program_and_all_it_started(a_program, monkeypatch, answers, runs, found):
    """What the account of the job leaves out: all that is committed but what is private. A program that ends between two looks
    is no program nobody can watch."""
    def information(process, kind, out, size):
        memory = out._obj
        assert (process, kind, size) == (0x51, 2, 32)
        memory.AvailableCommit, memory.PrivateCommitUsage, memory.PeakPrivateCommitUsage, memory.TotalCommitUsage = 1, 20, 9999, 720
        return answers
    monkeypatch.setattr(win_spawn, "api", lambda: types.SimpleNamespace(GetProcessInformation=information))
    monkeypatch.setattr(win_spawn._winapi, "WaitForSingleObject", lambda handle, ms: 258 if runs else 0)
    monkeypatch.setattr(ctypes, "get_last_error", lambda: 31, raising=False)
    monkeypatch.setattr(ctypes, "WinError", lambda code, text: OSError(code, text), raising=False)
    program = win_spawn.Contained(["x"], 0x51, 2, None, None)
    if found is OSError:
        with pytest.raises(OSError):
            program.shared()
    else:
        assert program.shared() == found


def test_output_that_does_not_end_holds_nobody(a_program):
    """javac is gone and something it left keeps its output open."""
    never = threading.Event()
    stream = types.SimpleNamespace(read=lambda: never.wait(30.0) and b"", close=lambda: None)
    began = time.monotonic()
    with pytest.raises(win_spawn.subprocess.TimeoutExpired):
        win_spawn.Contained(["javac"], 0x51, 2, stream, None).communicate(0.2)
    assert time.monotonic() - began < 5.0
    never.set()


def test_a_message_of_the_job_arrives_and_a_silence_is_none(job_windows):
    fake, job = job_windows(), win_spawn.Job(win_limits.limits("python", 4))
    said = [win_spawn.ACTIVE_PROCESS_LIMIT]

    def answer(_port, message, _key, _value, _milliseconds):
        if not said:
            return 0
        message._obj.value = said.pop()
        return 1
    fake.GetQueuedCompletionStatus = answer
    assert job.next_message(0.1) == win_spawn.ACTIVE_PROCESS_LIMIT and job.next_message(0.1) is None


# ── the container and the entry on the app's folder ────────────────────────

class ContainerWindows:
    """``userenv``'s two calls."""

    def __init__(self, created: int, folder: int = 0) -> None:
        self.created, self.folder, self.calls, self.held = created, folder, [], ctypes.create_unicode_buffer("C:\\P\\AC")

    def CreateAppContainerProfile(self, name, _display, _description, capabilities, count, out):
        self.calls.append(("create", name, capabilities, count))
        out._obj.value = 0x77 if self.created == 0 else None
        return self.created

    def GetAppContainerFolderPath(self, sid, out):
        self.calls.append(("folder", sid))
        out._obj.value = ctypes.addressof(self.held) if self.folder == 0 else None
        return self.folder

    def FreeSid(self, sid):
        self.calls.append(("free sid", sid.value))

    def CoTaskMemFree(self, address):
        self.calls.append(("free folder", address.value == ctypes.addressof(self.held)))


@pytest.fixture
def raises_its_number(monkeypatch):
    def error(code, text):
        made = OSError(code, text)
        made.winerror = code
        return made
    monkeypatch.setattr(ctypes, "WinError", error, raising=False)
    monkeypatch.setattr(ctypes, "get_last_error", lambda: 5, raising=False)


@pytest.mark.parametrize("created, frees", [(0, [("free sid", 0x77)]), (-2147024713, [])])
def test_the_container_is_made_once_and_then_found(monkeypatch, raises_its_number, created, frees):
    """0x800700B7: the account has it already."""
    fake = ContainerWindows(created)
    monkeypatch.setattr(win_spawn, "api", lambda: fake)
    monkeypatch.setattr(win_spawn.code_transport, "current_user_sid", lambda: "S-1-5-21-7")
    monkeypatch.setattr(win_spawn.win_acl, "take_its_registry", lambda user: fake.calls.append(("registry", user)))
    sid = win_spawn.package_sid()
    assert win_spawn.open_container() == win_spawn.Container(sid, "C:\\P\\AC")
    assert fake.calls == [("create", "EduBotics.Station.Sandbox", None, 0), *frees,
                          ("registry", "S-1-5-21-7"),
                          ("folder", sid), ("free folder", True)]


@pytest.mark.parametrize("created, folder", [(-2147024891, 0), (0, -2147024894)])
def test_a_pc_that_gives_no_container_is_an_error(monkeypatch, raises_its_number, created, folder):
    monkeypatch.setattr(win_spawn, "api", lambda: ContainerWindows(created, folder))
    monkeypatch.setattr(win_spawn.code_transport, "current_user_sid", lambda: "S-1-5-21-7")
    monkeypatch.setattr(win_spawn.win_acl, "take_its_registry", lambda user: None)
    with pytest.raises(OSError):
        win_spawn.open_container()


REGISTRY = r"Software\Classes\Local Settings\Software\Microsoft\Windows\CurrentVersion\AppContainer"
STORAGE, MAPPING = REGISTRY + r"\Storage\edubotics.station.sandbox", REGISTRY + "\\Mappings\\" + win_acl.package_sid()


class Hive:
    """The user's keys: name -> the names below it. ``shut``: a list that leaves its owner nothing but the right to write
    another one, as a program can lay a key. ``locked``: not even that."""

    def __init__(self, monkeypatch, below: dict, shut=(), locked=(), answer: int = 0) -> None:
        self.below, self.shut, self.locked, self.taken, self.lists, self._open = below, set(shut), locked, [], [], None
        monkeypatch.setattr(win_acl, "api", lambda: types.SimpleNamespace(
            ConvertStringSecurityDescriptorToSecurityDescriptorW=self._convert, LocalFree=lambda made: self.lists.append(made.value),
            RegSetKeySecurity=lambda key, what, made: self._take(key, what, made.value) or answer))
        monkeypatch.setitem(sys.modules, "winreg", types.SimpleNamespace(
            OpenKey=self._opened, HKEY_CURRENT_USER="HKCU", KEY_READ=0x20019,
            QueryInfoKey=lambda path: (len(below[path]), 0, 0), EnumKey=lambda path, number: below[path][number]))

    class _Key(str):
        def __int__(self) -> int:
            return 0x70

    @contextlib.contextmanager
    def _key(self, path):
        self._open = path
        yield self._Key(path)

    def _opened(self, hive, path, reserved, rights):
        assert (hive, reserved) == ("HKCU", 8), "a link itself, not the key it leads to"
        if "\0" in path:
            raise ValueError("embedded null character")
        if path not in self.below:
            raise FileNotFoundError(2, "no such key")
        if path in self.locked or path in self.shut and rights != 0x40000:
            raise PermissionError(5, "Access is denied")
        return self._key(path)

    def _convert(self, sddl, revision, out, _size):
        self.lists.append(sddl)
        out._obj.value = 0x71
        return 1

    def _take(self, key, what, made) -> None:
        assert (key, what, made) == (0x70, 4, 0x71)
        self.taken.append(self._open)
        self.shut.discard(self._open)


CHILDREN = {STORAGE: ["Children"], STORAGE + r"\Children": ["x"], STORAGE + r"\Children\x": [],
            MAPPING: ["Children"], MAPPING + r"\Children": []}


@pytest.mark.parametrize("there", [(STORAGE, MAPPING), (STORAGE,), (MAPPING,), ()])
def test_what_windows_keeps_for_the_container_becomes_the_users_alone(monkeypatch, there, caplog):
    """Windows lays an open ``Children`` in both places (runs 51463300540 and 51672058026), and the list of the key above
    reaches nothing that is there already: every key is taken by itself. The user is named: were the key's owner somebody
    else, „the owner" would lock the user out for good. One place that is not there spares nothing of the other, and is
    said: a Windows that lays it later would leave it open."""
    hive = Hive(monkeypatch, {key: below for key, below in CHILDREN.items() if key.startswith(there or ("-",))})
    win_acl.take_its_registry("S-1-5-21-7")
    assert sorted(hive.taken) == sorted(key for key in hive.below if key != MAPPING)
    assert hive.lists == ["D:P(A;OICI;KA;;;S-1-5-21-7)(A;OICI;KA;;;SY)(A;OICI;KA;;;BA)", 0x71]
    assert [place in caplog.text for place in (STORAGE, MAPPING)] == [place not in there for place in (STORAGE, MAPPING)]


def test_a_place_that_stays_open_is_an_error(monkeypatch, raises_its_number):
    hive = Hive(monkeypatch, CHILDREN, answer=5)
    with pytest.raises(OSError, match="AppContainer"):       # it names the key, for whoever has to repair it
        win_acl.take_its_registry("S-1-5-21-7")
    assert len(hive.taken) == 1, "and no program starts"


def test_a_key_that_shuts_the_user_out_is_taken_all_the_same(monkeypatch):
    """As its owner he may still write a new list, and nothing else: so that comes first."""
    laid = MAPPING + r"\Children\zu"
    hive = Hive(monkeypatch, {**CHILDREN, MAPPING + r"\Children": ["zu"], laid: ["tief"], laid + r"\tief": []},
                shut=[laid, laid + r"\tief"])
    win_acl.take_its_registry("S-1-5-21-7")
    assert hive.shut == set() and {laid, laid + r"\tief"} <= set(hive.taken)


def test_a_key_its_owner_may_not_even_take_is_an_error_that_names_it(monkeypatch):
    """The student calls the IT, and the log is all they have to go by (docs/KNOWN-ISSUES.md)."""
    laid = MAPPING + r"\Children\zu"
    Hive(monkeypatch, {**CHILDREN, MAPPING + r"\Children": ["zu"], laid: []}, locked=[laid])
    with pytest.raises(PermissionError) as refused:
        win_acl.take_its_registry("S-1-5-21-7")
    assert repr(laid) in str(refused.value)


def test_a_name_nobody_can_open_is_an_error_that_names_it(monkeypatch):
    """The kernel takes a name with a NUL in it and Win32 cannot spell one. No program starts beside such a key, and the
    broker says so: an ``OSError`` is what it catches."""
    Hive(monkeypatch, {**CHILDREN, MAPPING + r"\Children": ["ein\0name"]})
    with pytest.raises(OSError, match="Children.*ein.*name"):
        win_acl.take_its_registry("S-1-5-21-7")


USER, IN = "(A;ID;FA;;;S-1-5-21-7)", "(A;{}ID;0x1200a9;;;" + SID + ")"


class AclWindows:
    """Access lists as text, by path. What is written to a folder is handed down to what lies below it, but not to
    ``passed_by``: a file whose list is protected, as run 51450109919 met one."""

    def __init__(self, folder: Path, fail=None, passed_by=(), stays_shut=()) -> None:
        self.fail, self.calls, self.held, self._next = fail, [], {}, 0x1000
        self.folder, self.passed_by, self.stays_shut = folder, set(map(str, passed_by)), set(map(str, stays_shut))
        self.lists = {str(path): "D:AI" + USER for path in (folder, *folder.rglob("*"))}

    def _give(self, out, what):
        self._next += 0x10
        out._obj.value, self.held[self._next] = self._next, what

    def _code(self, name):
        return 5 if self.fail == name else 0

    def GetNamedSecurityInfoW(self, path, kind, what, owner, group, dacl, sacl, descriptor):
        self.calls.append(("read", path, kind, what))
        if not self._code("read"):
            if dacl is not None:
                dacl._obj.value = 0x1            # inside the descriptor: freed with it, never by itself
            self._give(descriptor, self.lists[path])
        return self._code("read")

    def ConvertSecurityDescriptorToStringSecurityDescriptorW(self, descriptor, _revision, what, text, _size):
        assert what == 0x4
        self._text = ctypes.create_unicode_buffer(self.held[descriptor.value])
        self._give(text, "the text")
        self.held[ctypes.addressof(self._text)] = self.held.pop(text._obj.value)
        text._obj.value = ctypes.addressof(self._text)
        return 1

    def ConvertStringSidToSidW(self, text, out):
        self._give(out, text)
        return 1

    def SetEntriesInAclW(self, count, entry, old, new):
        found = entry._obj
        self.calls.append(("merge", count, found.grfAccessPermissions, found.grfAccessMode, found.grfInheritance,
                           found.TrusteeForm, self.held[found.ptstrName]))
        if not self._code("merge"):
            self._give(new, "with the container")
        return self._code("merge")

    def SetNamedSecurityInfoW(self, path, kind, what, owner, group, dacl, sacl):
        self.calls.append(("write", path, kind, what, owner, group, sacl))
        if self._code("write"):
            return 5
        if path == str(self.folder):
            assert self.held[dacl.value] == "with the container" and what == 0x4
            self.lists[path] += IN.format("OICI")
            below = set(self.lists) - {path} - self.passed_by
        else:                                    # an empty list that is not protected: only what the folder hands down
            assert what == 0x20000004 and bytes(dacl) == b"\2\0\x08\0\0\0\0\0"
            below = {path}
        for one in below - self.stays_shut:
            self.lists[one] = "D:AI" + USER + IN.format("")
        return 0

    def LocalFree(self, address):
        if address.value:
            del self.held[address.value]


@pytest.fixture
def runtime(tmp_path):
    for name in ("python/python.exe", "python/Lib/os.py", "runner/edubotics.jar"):
        path = tmp_path / "sandbox" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    return tmp_path / "sandbox"


def _windows_lists(monkeypatch, *how, **more) -> AclWindows:
    fake = AclWindows(*how, **more)
    for module in (win_acl, win_api):
        monkeypatch.setattr(module, "api", lambda: fake)
    return fake


@pytest.mark.parametrize("fail", [None, "read", "merge", "write"])
def test_the_folder_gets_one_entry_beside_those_it_has(monkeypatch, raises_its_number, runtime, fail):
    fake = _windows_lists(monkeypatch, runtime, fail)
    if fail is None:
        assert win_acl.first_unshared(SID, runtime) == str(runtime)
        fake.calls.clear()
        win_acl.grant_runtime(SID, runtime)
        assert [call for call in fake.calls if call[0] != "read"] == [
            ("merge", 1, 0x1200A9, 1, 0x3, 0, SID),      # read and execute, granted, to all below, for a SID
            ("write", str(runtime), 1, 0x4, None, None, None)], "the list alone: neither owner nor inheritance is touched"
        assert win_acl.first_unshared(SID, runtime) is None
    else:
        with pytest.raises(OSError):
            win_acl.grant_runtime(SID, runtime)
    assert fake.held == {}


def test_a_file_the_folders_entry_did_not_reach_is_let_in_by_itself(monkeypatch, raises_its_number, runtime):
    fake = _windows_lists(monkeypatch, runtime, passed_by=[runtime / "runner" / "edubotics.jar"])
    win_acl.grant_runtime(SID, runtime)
    assert [call[1] for call in fake.calls if call[0] == "write"] == [str(runtime), str(runtime / "runner" / "edubotics.jar")]
    assert win_acl.first_unshared(SID, runtime) is None and fake.held == {}


def test_a_file_that_stays_shut_is_named_and_the_grant_did_not_go_well(monkeypatch, raises_its_number, runtime):
    jar = runtime / "runner" / "edubotics.jar"
    fake = _windows_lists(monkeypatch, runtime, passed_by=[jar], stays_shut=[jar])
    with pytest.raises(PermissionError, match="edubotics.jar"):
        win_acl.grant_runtime(SID, runtime)
    assert win_acl.first_unshared(SID, runtime) == str(jar) and fake.held == {}


@pytest.mark.parametrize("letters, let_in", [
    (IN.format("OICI"), True), ("(A;ID;FA;;;" + SID + ")", True), ("(A;OICIIOID;0x1200a9;;;" + SID + ")", False),
    ("(A;ID;0x100081;;;" + SID + ")", False), ("(D;ID;0x1200a9;;;" + SID + ")", False), ("(A;ID;0x1200a9;;;" + SID + "9)", False),
    ("(A;ID;0x1200a9;;;AC)", False)])
def test_only_an_entry_of_the_containers_own_lets_it_in(monkeypatch, runtime, letters, let_in):
    """Not one that is only handed on, not one that denies, not ALL APPLICATION PACKAGES', which hardened PCs take off."""
    fake = _windows_lists(monkeypatch, runtime)
    fake.lists = {path: "D:AI" + USER + letters for path in fake.lists}
    assert (win_acl.first_unshared(SID, runtime) is None) is let_in


def test_one_file_or_folder_is_opened_up_for_the_broker(monkeypatch, raises_its_number):
    calls = []

    def convert(sddl, _revision, out, _size):
        out._obj.value = 0x71
        calls.append(sddl)
        return 1
    fake = types.SimpleNamespace(ConvertStringSecurityDescriptorToSecurityDescriptorW=convert,
                                 SetFileSecurityW=lambda path, what, given: calls.append((path, what, given.value)) or len(calls) < 4,
                                 LocalFree=lambda given: calls.append(("free", given.value)))
    for module in (win_acl, win_api):
        monkeypatch.setattr(module, "api", lambda: fake)
    win_acl.let_everybody_in("C:\\zu")
    assert calls == ["D:(A;;FA;;;WD)", ("C:\\zu", 4, 0x71), ("free", 0x71)]
    with pytest.raises(OSError):
        win_acl.let_everybody_in("C:\\zu")


def test_the_installer_hears_that_the_folder_could_not_be_shared(monkeypatch, capsys):
    shared = []
    monkeypatch.setattr(win_acl, "grant_runtime", lambda sid, folder: shared.append((sid, folder)))
    assert win_acl.main(["--grant-runtime", "C:\\s"]) == 0 and shared == [(win_spawn.package_sid(), "C:\\s")]

    def refused(*_):
        raise PermissionError(5, "SetNamedSecurityInfoW failed")
    monkeypatch.setattr(win_acl, "grant_runtime", refused)
    assert win_acl.main(["--grant-runtime", "C:\\s"]) == 1 and "SetNamedSecurityInfoW" in capsys.readouterr().err
    assert win_acl.main(["--grant-runtime"]) == 2
