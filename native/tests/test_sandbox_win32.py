# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""How the sandbox speaks to Windows (spec C, C6-03): the layout of what it hands over, the order of the calls, and that a
start that fails at any of them leaves nothing open. Windows itself is a record of calls here; what it does with them is
``test_sandbox_windows.py``'s."""

from __future__ import annotations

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
             win_api.CpuRate: 8, win_api.JobAccounting: 96}
    assert {kind: ctypes.sizeof(kind) for kind in sizes} == sizes
    offsets = {(win_api.StartupInfoEx, "dwFlags"): 60, (win_api.StartupInfoEx, "hStdInput"): 80,
               (win_api.StartupInfoEx, "lpAttributeList"): 104, (win_api.SecurityCapabilities, "CapabilityCount"): 16,
               (win_api.JobAccounting, "WrittenBytes"): 80}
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
    (limits_kind, limits), (ui_kind, ui), (cpu_kind, cpu) = fake.calls
    assert (limits_kind, ui_kind, cpu_kind) == (9, 4, 15)
    basic = limits.BasicLimitInformation
    assert (basic.LimitFlags, basic.ActiveProcessLimit, basic.PriorityClass, limits.JobMemoryLimit) == (
        win_limits.LIMIT_FLAGS, 32, 0x4000, 512), "behind the PC's other programs, and no place of its own choice"
    assert ui.value == 0xFF and (cpu.ControlFlags, cpu.CpuRate) == (5, 1250)


def test_a_jobs_place_is_changed_and_no_other_limit_with_it(job_windows):
    fake = job_windows()
    job = win_spawn.Job(win_limits.Limits(memory=512, processes=32, cpu_rate=1250))
    job.stands(win_limits.NORMAL_PRIORITY_CLASS)
    kind, limits = fake.calls[-1]
    basic = limits.BasicLimitInformation
    assert (len(fake.calls), kind, basic.PriorityClass) == (4, 9, 0x20)
    assert (basic.LimitFlags, basic.ActiveProcessLimit, limits.JobMemoryLimit) == (win_limits.LIMIT_FLAGS, 32, 512)


@pytest.mark.parametrize("fail", [9, 4, 15])
def test_a_job_that_misses_one_limit_is_no_job(job_windows, fail):
    fake = job_windows(fail)
    with pytest.raises(OSError):
        win_spawn.Job(win_limits.limits("python", 4))
    assert fake.closed == [0x50]


def test_a_job_says_what_its_programs_wrote(job_windows):
    fake = job_windows()

    def query(job, kind, value, size, returned):
        found = value._obj
        assert (job, kind, size, returned) == (0x50, 8, ctypes.sizeof(found), None)
        found.ReadBytes, found.WrittenBytes, found.OtherBytes = 1, 4711, 2
        return 1
    fake.QueryInformationJobObject = query
    job = win_spawn.Job(win_limits.Limits(memory=512, processes=32, cpu_rate=1250))
    assert job.written() == 4711
    fake.QueryInformationJobObject = lambda *_: 0
    with pytest.raises(OSError):
        job.written()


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


def test_output_that_does_not_end_holds_nobody(a_program):
    """javac is gone and something it left keeps its output open."""
    never = threading.Event()
    stream = types.SimpleNamespace(read=lambda: never.wait(30.0) and b"", close=lambda: None)
    began = time.monotonic()
    with pytest.raises(win_spawn.subprocess.TimeoutExpired):
        win_spawn.Contained(["javac"], 0x51, 2, stream, None).communicate(0.2)
    assert time.monotonic() - began < 5.0
    never.set()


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
    sid = win_spawn.package_sid()
    assert win_spawn.open_container() == win_spawn.Container(sid, "C:\\P\\AC")
    assert fake.calls == [("create", "EduBotics.Station.Sandbox", None, 0), *frees, ("folder", sid), ("free folder", True)]


@pytest.mark.parametrize("created, folder", [(-2147024891, 0), (0, -2147024894)])
def test_a_pc_that_gives_no_container_is_an_error(monkeypatch, raises_its_number, created, folder):
    monkeypatch.setattr(win_spawn, "api", lambda: ContainerWindows(created, folder))
    with pytest.raises(OSError):
        win_spawn.open_container()


ICACLS = """#!/bin/sh
echo "$@" > "$0.asked"
[ -d "$1" ] || { echo "Das System kann die angegebene Datei nicht finden." >&2; exit 2; }
"""


def test_the_installer_has_windows_write_the_containers_one_entry(monkeypatch, capsys, tmp_path):
    """Read and execute, handed down to all in it: by Windows' own tool, on Windows the real one."""
    folder = tmp_path / "Jörg Müller" / "sandbox"
    folder.mkdir(parents=True)
    (folder / "x.txt").write_text("x", encoding="utf-8")
    entry = f"*{win_spawn.package_sid()}:(OI)(CI)RX"
    if sys.platform != "win32":
        tool = tmp_path / "System32" / "icacls.exe"
        tool.parent.mkdir()
        tool.write_text(ICACLS, encoding="utf-8")
        tool.chmod(0o700)
        monkeypatch.setenv("SYSTEMROOT", str(tmp_path))
    assert win_acl.main(["--grant-runtime", str(folder)]) == 0
    if sys.platform != "win32":
        assert Path(f"{tool}.asked").read_text(encoding="utf-8").strip() == f"{folder} /grant:r {entry} /Q"
    else:
        import subprocess
        said = subprocess.run(["icacls", str(folder / "x.txt")], capture_output=True, text=True, errors="replace", check=True, timeout=60).stdout
        assert any(name in said for name in (win_spawn.package_sid(), win_spawn.CONTAINER_NAME)), said
    assert win_acl.main(["--grant-runtime", str(folder / "nirgends")]) == 1
    assert "could not be shared" in capsys.readouterr().err
    assert win_acl.main(["--grant-runtime"]) == 2
