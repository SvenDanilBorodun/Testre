# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""How every process starts another and talks to it (spec C, C4-05 acceptance 7; Appendix 4 B1.3, F-14).

``edubotics_proc.spawn.spawn_child`` is the one start site, ``edubotics_proc.channel`` the control channel and
``edubotics_proc.jobs`` the kill-on-close Job Object. A real parent is started the way the host starts: with no
standard streams of its own (``pythonw.exe`` on Windows; on POSIX an interpreter whose descriptors 0-2 were closed
before it started, so its ``sys.stdout`` is ``None`` as under ``pythonw``). It spawns a child that reports what it
got: its own streams, the secret only on stdin, ``-X utf8 -I`` (and ``python.exe`` under a ``pythonw`` parent),
exactly the control end beyond the three standard handles (an inheritable canary of the parent's must not arrive),
and on Windows no console window. The Windows cases (the console window by ``EnumWindows``, the Job's membership and
its kill-on-close both ways) run on the Windows leg; a ``depsfree`` test names them, so dropping one fails
everywhere. The AST fence finds no other process start in ``native/engine``, ``native/capture``, ``native/host`` or
``native/sandbox``.
"""

from __future__ import annotations

import ast
import contextlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import textwrap
import threading
import time
import types

import pytest

REPO = Path(__file__).resolve().parents[2]
ENGINE = REPO / "native" / "engine"
sys.path.insert(0, str(ENGINE))
from edubotics_proc import channel, jobs, spawn  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import ast_fence  # noqa: E402

# A parent and its child took 0.3 s on a workstation; a 2-vCPU Windows runner as a standard user is far slower.
CHILD_TIMEOUT_S = 120
# An in-process channel round took milliseconds; a regression that blocks fails at this bound instead of hanging.
CHANNEL_BOUND_S = 10
CANARY = b"edubotics-canary-not-for-the-child"

# The child: reports what it got on its control channel, prints one line, ends at the channel's end.
CHILD = """
import json, os, sys
for _stream in (sys.stdout, sys.stderr):    # Windows' line ends on every platform (CPython's create_stdio)
    _stream.reconfigure(newline="\\r\\n")
sys.path.insert(0, sys.argv[1])
control, canary = int(sys.argv[2]), int(sys.argv[3])
secret = sys.stdin.readline().rstrip("\\n")
import threading
rest = []
reader = threading.Thread(target=lambda: rest.append(sys.stdin.read()), daemon=True)
reader.start()
reader.join(10)                                           # a closed pipe reads at once: a stdin left open fails here
report = {"stdout": sys.stdout is not None, "stderr": sys.stderr is not None, "stdin_then_eof": rest == [""],
          "interpreter": os.path.basename(sys.executable).lower(), "utf8_mode": sys.flags.utf8_mode,
          "isolated": sys.flags.isolated, "secret": secret, "secret_in_argv": any(secret in a for a in sys.argv),
          "secret_in_environment": any(secret in k or secret in v for k, v in os.environ.items())}
if os.name == "nt":
    import ctypes, _winapi
    report["console_window"] = bool(ctypes.WinDLL("kernel32").GetConsoleWindow())
    try:
        report["canary_inherited"] = _winapi.PeekNamedPipe(canary, 64)[0] == %(canary)r
    except OSError:
        report["canary_inherited"] = False
else:
    def is_open(fd):
        try:
            os.fstat(fd)
            return True
        except OSError:
            return False
    report["open_fds"] = [fd for fd in range(3, 1024) if is_open(fd)]
from edubotics_proc.channel import Channel
end = Channel.from_handle(control)
end.send("hello", report=report)
for line in end.lines():
    pass
sys.stdout.write("bye\\n")
""" % {"canary": CANARY}

# The parent: no standard streams of its own; spawns CHILD with a control channel and one secret line, and writes
# what it saw (or its traceback) to its result file.
PARENT = """
import json, os, sys, traceback
engine, result, child_source = sys.argv[1:4]
sys.path.insert(0, engine)
out = {"parent_stdout_is_none": sys.stdout is None and sys.stderr is None}
if os.name != "nt":
    for _ in range(3):
        os.open(os.devnull, os.O_RDWR)       # 0, 1 and 2 taken again, not inheritable (PEP 446)
try:
    from edubotics_proc import channel, spawn
    canary_read, canary_write = os.pipe()
    os.write(canary_write, %(canary)r)
    if os.name == "nt":
        import msvcrt
        canary = msvcrt.get_osfhandle(canary_read)
        os.set_handle_inheritable(canary, True)
    else:
        canary = canary_read
        os.set_inheritable(canary, True)
    parent_end, child_end = channel.pair()
    secret = "secret-" + os.urandom(8).hex()
    child = spawn.spawn_child(spawn.python_argv("-c", child_source, engine, str(child_end.number), str(canary)),
                              inherit_handles=[child_end.number], stdin_lines=[secret])
    child_end.close()
    out.update(secret=secret, control=child_end.number, event=parent_end.receive(%(timeout)r))
    parent_end.close()
    out["stdout"] = child.stdout.read().decode("utf-8")
    out["stderr"] = child.stderr.read().decode("utf-8")
    out["exit"] = child.wait(%(timeout)r)
except BaseException:
    out["error"] = traceback.format_exc()
with open(result, "w", encoding="utf-8") as fh:
    json.dump(out, fh)
""" % {"canary": CANARY, "timeout": CHILD_TIMEOUT_S}

# POSIX: start the parent with descriptors 0-2 closed, as pythonw.exe starts without standard handles.
CLOSED_STDIO_LAUNCHER = """
import os, sys
for fd in (0, 1, 2):
    os.close(fd)
os.execv(sys.executable, [sys.executable, "-X", "utf8", "-I", *sys.argv[1:]])
"""


def _pythonw() -> str:
    return str(Path(sys.executable).with_name("pythonw.exe"))


def run_parent(tmp_path: Path, source: str, *args: str) -> dict:
    """Run ``source`` as a parent without standard streams; answer the JSON it wrote to its result file."""
    result = tmp_path / "result.json"
    if sys.platform == "win32":
        command = [_pythonw(), "-X", "utf8", "-I", "-c", source]
    else:
        command = [sys.executable, "-I", "-c", CLOSED_STDIO_LAUNCHER, "-c", source]
    parent = subprocess.Popen([*command, str(ENGINE), str(result), *args])
    assert parent.wait(CHILD_TIMEOUT_S) == 0
    out = json.loads(result.read_text(encoding="utf-8"))
    assert "error" not in out, out["error"]
    return out


@pytest.mark.depsfree
def test_a_child_gets_its_own_streams_the_secret_on_stdin_and_only_its_control_end(tmp_path):
    """F-14 under a parent without standard streams: the child's ``sys.stdout`` and ``sys.stderr`` exist (pipes the
    parent reads), its secret is its first stdin line and in neither its ``argv`` nor its environment, it runs
    ``-X utf8 -I`` (``python.exe`` under ``pythonw``), its control end is the only handle it inherited beyond the
    three standard ones (an inheritable canary of the parent's is not there), and the channel carries JSON lines
    both ways until the parent closes it."""
    out = run_parent(tmp_path, PARENT, CHILD)
    assert out["parent_stdout_is_none"] is True                      # the condition under test holds
    assert out["event"]["event"] == "hello"
    report = out["event"]["report"]
    assert report["stdout"] is True and report["stderr"] is True and report["stdin_then_eof"] is True
    assert report["secret"] == out["secret"]
    assert report["secret_in_argv"] is False and report["secret_in_environment"] is False
    assert report["utf8_mode"] == 1 and report["isolated"] == 1
    if sys.platform == "win32":
        assert report["interpreter"] == "python.exe"
        assert report["canary_inherited"] is False
        assert report["console_window"] is False
    else:
        assert report["open_fds"] == [out["control"]]
    assert out["stdout"].splitlines() == ["bye"] and out["exit"] == 0, out["stderr"]


NO_HANDLE_CHILD = """
import json, os, sys
canary = int(sys.argv[1])
if os.name == "nt":
    import _winapi
    try:
        inherited = _winapi.PeekNamedPipe(canary, 64)[0] == %(canary)r
    except OSError:
        inherited = False
    print(json.dumps({"canary_inherited": inherited}))
else:
    def is_open(fd):
        try:
            os.fstat(fd)
            return True
        except OSError:
            return False
    print(json.dumps({"open_fds": [fd for fd in range(3, 1024) if is_open(fd)]}))
""" % {"canary": CANARY}


@pytest.mark.depsfree
def test_a_child_given_no_handle_inherits_none():
    """Without ``inherit_handles`` a child gets the three standard handles and nothing else, also when the parent
    holds an inheritable one (on POSIX ``pass_fds`` makes ``close_fds`` true only when a descriptor is passed)."""
    read, write = os.pipe()
    try:
        os.write(write, CANARY)
        if sys.platform == "win32":
            import msvcrt
            canary = msvcrt.get_osfhandle(read)
            os.set_handle_inheritable(canary, True)
        else:
            canary = read
            os.set_inheritable(canary, True)
        child = spawn.spawn_child(spawn.python_argv("-c", NO_HANDLE_CHILD, str(canary)))
        out, err = child.communicate(timeout=CHILD_TIMEOUT_S)
    finally:
        os.close(read)
        os.close(write)
    assert child.returncode == 0, err.decode("utf-8", "replace")
    report = json.loads(out)
    assert report == ({"canary_inherited": False} if sys.platform == "win32" else {"open_fds": []})


@pytest.mark.depsfree
def test_a_secret_line_is_one_line():
    with pytest.raises(ValueError, match="newline"):
        spawn.spawn_child(spawn.python_argv("-c", "pass"), stdin_lines=["one\ntwo"])


@pytest.mark.depsfree
def test_a_python_child_runs_utf8_and_isolated_with_the_console_interpreter(monkeypatch):
    assert spawn.python_argv("-m", "edubotics_robot") == [sys.executable, "-X", "utf8", "-I", "-m", "edubotics_robot"]
    monkeypatch.setattr(sys, "executable", os.path.join("C:", "app", "python", "PythonW.exe"))
    assert spawn.python_argv()[0] == os.path.join("C:", "app", "python", "python.exe")


def _within(bound_s: float, function):
    """``function()``'s answer, or a failure after ``bound_s`` (a read that blocks fails here, never hangs)."""
    answer = {}
    worker = threading.Thread(target=lambda: answer.setdefault("value", function()), daemon=True)
    worker.start()
    worker.join(bound_s)
    assert not worker.is_alive(), f"{function} still blocks after {bound_s} s"
    return answer["value"]


@pytest.mark.depsfree
def test_the_channel_carries_json_lines_both_ways_and_ends_at_the_other_ends_close():
    parent, child_end = channel.pair()
    child = channel.Channel(child_end._connection)
    parent.send("shutdown", reason="window_closed")
    child.send("ready", internal_port=None, ingest_port=None, note="Grüße")
    first = _within(CHANNEL_BOUND_S, lambda: next(child.lines()))
    assert first == b'{"event": "shutdown", "reason": "window_closed"}\n'
    assert parent.receive(5.0) == {"event": "ready", "internal_port": None, "ingest_port": None, "note": "Grüße"}
    assert parent.receive(0.05) is None
    parent.close()
    assert _within(CHANNEL_BOUND_S, lambda: list(child.lines())) == []   # the end of the stream: the parent is gone
    with pytest.raises(OSError):
        child.send("ready")
    child.close()


class _WindowsPipeEnd:
    """What CPython's Windows ``PipeConnection`` does once the other end is closed: ``poll`` runs
    ``_winapi.PeekNamedPipe`` unguarded, which raises ``BrokenPipeError`` (``ERROR_BROKEN_PIPE``)."""

    def poll(self, timeout):
        raise BrokenPipeError(32, "The pipe has been ended")


@pytest.mark.depsfree
def test_the_end_of_the_channel_is_eof_on_windows_too():
    """The station waits with ``receive``: the other end's close is ``EOFError`` on every platform (POSIX: ``poll``
    says readable and ``recv_bytes`` raises ``EOFError``; Windows: ``poll`` raises ``BrokenPipeError``)."""
    with pytest.raises(EOFError):
        channel.Channel(_WindowsPipeEnd()).receive(1.0)
    parent, child_end = channel.pair()
    child_end.close()
    with pytest.raises(EOFError):
        parent.receive(1.0)
    parent.close()


@pytest.mark.depsfree
def test_a_line_longer_than_the_bound_ends_the_channel():
    parent, child_end = channel.pair()
    child = channel.Channel(child_end._connection)
    sender = threading.Thread(target=lambda: _quietly(parent.send, "x", pad="a" * channel.MAX_LINE_BYTES), daemon=True)
    sender.start()
    lines = []
    reader = threading.Thread(target=lambda: lines.extend(child.lines()), daemon=True)
    reader.start()
    reader.join(CHANNEL_BOUND_S)
    assert not reader.is_alive() and lines == [], "an over-long line did not end the channel"
    child.close()
    parent.close()
    sender.join(CHILD_TIMEOUT_S)


def _quietly(call, *args, **kwargs) -> None:
    try:
        call(*args, **kwargs)
    except OSError:
        pass                     # the reader ended the channel mid-message


@pytest.mark.depsfree
def test_sends_from_many_threads_arrive_whole():
    """``send`` may be called from any thread: lines of 20 KiB (each written to the pipe in more than one piece)
    from eight threads at once all arrive whole and in each thread's order."""
    parent, child_end = channel.pair()
    child = channel.Channel(child_end._connection)
    threads = [threading.Thread(target=lambda n=n: [_quietly(child.send, "x", n=n, i=i, pad="p" * 20000)
                                                    for i in range(20)], daemon=True) for n in range(8)]
    received = []
    reader = threading.Thread(target=lambda: received.extend(parent.receive(CHANNEL_BOUND_S) for _ in range(160)),
                              daemon=True)
    reader.start()
    for thread in threads:
        thread.start()
    end = time.monotonic() + CHANNEL_BOUND_S
    for thread in threads + [reader]:
        thread.join(max(0.0, end - time.monotonic()))
    assert not reader.is_alive(), "the reader is stuck: the lines did not arrive whole"
    assert len(received) == 160 and all(event and len(event["pad"]) == 20000 for event in received)
    for n in range(8):
        assert [event["i"] for event in received if event["n"] == n] == list(range(20))
    parent.close()
    child.close()


@pytest.mark.depsfree
def test_a_handle_that_is_no_channel_end_is_refused(tmp_path):
    path = tmp_path / "file"
    path.write_bytes(b"x")
    with open(path, "rb") as fh:
        number = fh.fileno()
        if sys.platform == "win32":
            import msvcrt
            number = msvcrt.get_osfhandle(number)
        with pytest.raises(channel.ChannelError):
            channel.Channel.from_handle(number)
    if sys.platform != "win32":
        import socket

        read, write = os.pipe()
        try:
            with pytest.raises(channel.ChannelError, match="not a socket"):
                channel.Channel.from_handle(read)
        finally:
            os.close(read)
            os.close(write)
        for kind, refusal in ((socket.SOCK_STREAM, "not connected"), (socket.SOCK_DGRAM, "not a stream socket")):
            with socket.socket(socket.AF_UNIX, kind) as unconnected:
                with pytest.raises(channel.ChannelError, match=refusal):
                    channel.Channel.from_handle(unconnected.fileno())


# winnt.h / tlhelp32.h on 64-bit Windows (MS Learn): LARGE_INTEGER 8, DWORD 4, SIZE_T and ULONG_PTR 8, LONG 4.
BASIC_LIMIT_LAYOUT = [("PerProcessUserTimeLimit", 0, 8), ("PerJobUserTimeLimit", 8, 8), ("LimitFlags", 16, 4),
                      ("MinimumWorkingSetSize", 24, 8), ("MaximumWorkingSetSize", 32, 8), ("ActiveProcessLimit", 40, 4),
                      ("Affinity", 48, 8), ("PriorityClass", 56, 4), ("SchedulingClass", 60, 4)]
THREAD_ENTRY_LAYOUT = [("dwSize", 0, 4), ("cntUsage", 4, 4), ("th32ThreadID", 8, 4), ("th32OwnerProcessID", 12, 4),
                       ("tpBasePri", 16, 4), ("tpDeltaPri", 20, 4), ("dwFlags", 24, 4)]


def _layout(structure) -> list:
    return [(name, getattr(structure, name).offset, getattr(structure, name).size) for name, _ in structure._fields_]


@pytest.mark.depsfree
def test_the_job_structures_have_windows_layout():
    """``JOBOBJECT_EXTENDED_LIMIT_INFORMATION`` is 144 bytes, ``IoInfo`` at 64, and its basic part and
    ``THREADENTRY32`` have each member at Windows' offset AND width (a 64-bit ``LimitFlags`` would sit at the same
    offset in the same 144 bytes); the structures use Windows' widths, so every platform checks them."""
    import ctypes

    assert ctypes.sizeof(ctypes.c_void_p) == 8
    extended, thread_entry = jobs._types()
    basic = dict(extended._fields_)["BasicLimitInformation"]
    assert ctypes.sizeof(extended) == 144 and ctypes.sizeof(thread_entry) == 28
    assert extended.IoInfo.offset == 64
    assert _layout(basic) == BASIC_LIMIT_LAYOUT and ctypes.sizeof(basic) == 64
    assert _layout(thread_entry) == THREAD_ENTRY_LAYOUT


class _FakeStream:
    def __init__(self) -> None:
        self.closed = False
        self.written = b""

    def write(self, data: bytes) -> int:
        self.written += data
        return len(data)

    def close(self) -> None:
        self.closed = True


class _FakePopen:
    """A child created ``CREATE_SUSPENDED``: it never ends by itself, so a ``wait`` that nobody's kill ends is
    the hang (reported after ``CHANNEL_BOUND_S``, never waited out)."""

    def __init__(self, argv, **options) -> None:
        self.options = options
        self.pid, self._handle = 4242, 0x7A0
        self.killed = threading.Event()
        self.events = []
        self.stdin = _FakeStream() if options["stdin"] == subprocess.PIPE else None
        self.stdout, self.stderr = _FakeStream(), _FakeStream()
        self.streams = (self.stdin, self.stdout, self.stderr)

    def kill(self) -> None:
        self.events.append("kill")
        self.killed.set()

    def wait(self, timeout=None):
        self.events.append("wait")
        if not self.killed.wait(CHANNEL_BOUND_S if timeout is None else min(timeout, CHANNEL_BOUND_S)):
            raise AssertionError("waited on a suspended child that nobody ended: this wait never returns")
        return 1


class _FakeKernel32:
    """``kernel32`` as ``jobs.py`` calls it, recording each call; ``fail`` names the ONE call that fails. It has no
    ``OpenProcess``: the child is reached through its own process handle (``Popen._handle``), never by its id."""

    def __init__(self, fail=None, threads=((4242, 11), (4242, 12), (999, 13))) -> None:
        self.fail, self.threads, self.calls = fail, threads, []

    def CreateJobObjectW(self, attributes, name):
        self.calls.append(("CreateJobObjectW",))
        return None if self.fail == "create_job" else 0x50

    def SetInformationJobObject(self, job, info_class, limits, size):
        self.calls.append(("SetInformationJobObject", info_class, limits._obj.BasicLimitInformation.LimitFlags, size))
        return 0 if self.fail == "set_information" else 1

    def AssignProcessToJobObject(self, job, process):
        self.calls.append(("AssignProcessToJobObject", job, process))
        return 0 if self.fail == "assign" else 1

    def GetCurrentProcess(self):
        return -1

    def TerminateJobObject(self, job, code):
        self.calls.append(("TerminateJobObject", job, code))
        return 0 if self.fail == "terminate" else 1

    def CreateToolhelp32Snapshot(self, flags, pid):
        self._entries = iter(self.threads)
        return 0x60

    def _next(self, entry) -> int:
        try:
            owner, thread = next(self._entries)
        except StopIteration:
            return 0
        entry._obj.th32OwnerProcessID, entry._obj.th32ThreadID = owner, thread
        return 1

    def Thread32First(self, snapshot, entry):
        return self._next(entry)

    def Thread32Next(self, snapshot, entry):
        return self._next(entry)

    def OpenThread(self, access, inherit, thread_id):
        self.calls.append(("OpenThread", thread_id))
        return 0x100 + thread_id

    def ResumeThread(self, thread):
        self.calls.append(("ResumeThread", thread))
        return 0xFFFFFFFF if self.fail == "resume" else 1

    def CloseHandle(self, handle):
        self.calls.append(("CloseHandle", handle))
        return 1


def _windows_spawn(monkeypatch, kernel32):
    """``spawn_child``'s Windows branch on any platform: its ``subprocess`` and ``kernel32`` are fakes, ``jobs``
    is the real module with a fresh job; ``kernel32`` an exception raises from ``jobs._kernel32`` itself."""
    import ctypes
    import types

    children = []

    def popen(argv, **options):
        children.append(_FakePopen(argv, **options))
        return children[-1]

    def load():
        if isinstance(kernel32, BaseException):
            raise kernel32
        return kernel32
    monkeypatch.setattr(spawn, "sys", types.SimpleNamespace(platform="win32", executable=sys.executable))
    monkeypatch.setattr(spawn, "subprocess", types.SimpleNamespace(
        PIPE=subprocess.PIPE, DEVNULL=subprocess.DEVNULL, Popen=popen, STARTUPINFO=lambda **kwargs: kwargs,
        TimeoutExpired=subprocess.TimeoutExpired))
    monkeypatch.setattr(spawn, "os", types.SimpleNamespace(set_handle_inheritable=lambda handle, value: None,
                                                           path=os.path))
    monkeypatch.setattr(jobs, "_kernel32", load)
    monkeypatch.setattr(jobs, "_job", None)
    monkeypatch.setattr(ctypes, "get_last_error", lambda: 5, raising=False)
    monkeypatch.setattr(ctypes, "WinError", lambda code, text: OSError(code, text), raising=False)
    return children


@pytest.mark.depsfree
def test_the_child_joins_the_job_through_its_own_handle_and_runs():
    """The success path, simulated: the job kills on close and dies on an unhandled exception (no error dialog
    holds a child of a closed app), the child is assigned through ``Popen._handle``, each of ITS threads resumed."""
    kernel32 = _FakeKernel32()
    with pytest.MonkeyPatch.context() as monkeypatch:
        children = _windows_spawn(monkeypatch, kernel32)
        child = spawn.spawn_child(["child.exe"], inherit_handles=[7], stdin_lines=["secret"])
    assert children == [child]
    assert child.options["creationflags"] == spawn.CREATE_NO_WINDOW | spawn.CREATE_SUSPENDED
    assert ("SetInformationJobObject", jobs.JOB_OBJECT_EXTENDED_LIMIT_INFORMATION,
            jobs.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE | jobs.JOB_OBJECT_LIMIT_DIE_ON_UNHANDLED_EXCEPTION, 144) \
        in kernel32.calls
    assert ("AssignProcessToJobObject", 0x50, 0x7A0) in kernel32.calls
    assert [c for c in kernel32.calls if c[0] == "ResumeThread"] == [("ResumeThread", 0x10B), ("ResumeThread", 0x10C)]
    (stdin,) = child.streams[:1]
    assert child.events == [] and stdin.written == b"secret\n" and stdin.closed and child.stdin is None
    assert not child.stdout.closed and not child.stderr.closed


@pytest.mark.depsfree
@pytest.mark.parametrize("priority, number", [("BELOW_NORMAL", 0x4000), ("ABOVE_NORMAL", 0x8000), ("HIGH", 0x80)])
def test_a_child_is_created_in_its_priority_class(priority, number):
    with pytest.MonkeyPatch.context() as monkeypatch:
        _windows_spawn(monkeypatch, _FakeKernel32())
        child = spawn.spawn_child(["child.exe"], priority=getattr(spawn, priority))
    assert child.options["creationflags"] == spawn.CREATE_NO_WINDOW | spawn.CREATE_SUSPENDED | number


@pytest.mark.depsfree
@pytest.mark.parametrize("fails", [None, "set_information", "assign"])
def test_a_process_that_holds_its_own_priority_lets_a_child_with_another_out(fails):
    """The window's process and its browser (``jobs.this_process_goes``). A Windows that refuses has changed nothing: a child is told to leave a
    job only where one of ours allows it, or it would not start."""
    kernel32, child = _FakeKernel32(fails), {}
    with pytest.MonkeyPatch.context() as monkeypatch:
        _windows_spawn(monkeypatch, kernel32)
        monkeypatch.setattr(jobs, "sys", types.SimpleNamespace(platform="win32"))
        monkeypatch.setattr(jobs, "priority_held", False)
        with pytest.raises(OSError) if fails else contextlib.nullcontext():
            jobs.this_process_goes(spawn.STUDENT_SEES)
        for priority in (0, spawn.STUDENT_SEES):
            child[priority] = spawn.spawn_child(["child.exe"], priority=priority, kill_on_close=False).options["creationflags"]
    assert kernel32.calls[1][2] == jobs.JOB_OBJECT_LIMIT_PRIORITY_CLASS | jobs.JOB_OBJECT_LIMIT_BREAKAWAY_OK, "it ends nobody"
    assert fails == "set_information" or kernel32.calls[2] == ("AssignProcessToJobObject", 0x50, -1)
    assert kernel32.calls[-1] == ("CloseHandle", 0x50)
    assert [bool(child[priority] & spawn.CREATE_BREAKAWAY_FROM_JOB) for priority in child] == [False, not fails]


@pytest.mark.depsfree
def test_the_server_packages_workers_get_their_jobs():
    """C5-05: an edit or download worker gets a kill-on-close job of its own, which ``terminate`` ends with all it
    started; the Hugging Face worker, which ``multiprocessing`` starts, joins this process's job as it runs."""
    kernel32 = _FakeKernel32()
    with pytest.MonkeyPatch.context() as monkeypatch:
        _windows_spawn(monkeypatch, kernel32)
        own = jobs.new_job()
        assert kernel32.calls[1][2] & jobs.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE and jobs._job is None
        jobs.adopt_suspended(0x7A0, 4242, own + 1)
        jobs.adopt_running(0x7A1)
        jobs.terminate(own)
        jobs.close(own)
        assert jobs._job == 0x50, "adopt_running takes this process's one job"
        kernel32.fail = "terminate"
        with pytest.raises(OSError, match="TerminateJobObject"):
            jobs.terminate(own)
    assert [c for c in kernel32.calls if c[0] == "AssignProcessToJobObject"] == [
        ("AssignProcessToJobObject", 0x51, 0x7A0), ("AssignProcessToJobObject", 0x50, 0x7A1)]
    assert ("TerminateJobObject", 0x50, 1) in kernel32.calls and kernel32.calls[-2] == ("CloseHandle", 0x50)


@pytest.mark.depsfree
@pytest.mark.parametrize("fail", ["kernel32", "create_job", "set_information", "assign", "no_thread", "resume"])
def test_a_child_the_job_cannot_take_is_killed_waited_for_and_released(fail):
    """Every failure point of the adoption, simulated: ``spawn_child`` raises the failure, after killing the
    suspended child through its own handle, waiting for it (bounded) and closing its three pipes - never a
    ``wait`` on a child nothing ended (that hung forever), never a pipe left open."""
    kernel32 = OSError(126, "kernel32 could not be loaded") if fail == "kernel32" else _FakeKernel32(
        fail=fail, threads=((999, 13),) if fail == "no_thread" else ((4242, 11),))
    with pytest.MonkeyPatch.context() as monkeypatch:
        children = _windows_spawn(monkeypatch, kernel32)
        with pytest.raises(OSError) as raised:
            spawn.spawn_child(["child.exe"], inherit_handles=[7], stdin_lines=["secret"])
    (child,) = children
    assert type(raised.value) is OSError, raised.value
    assert child.events[:2] == ["kill", "wait"], child.events
    assert child.stdin.closed and child.stdout.closed and child.stderr.closed
    assert child.stdin.written == b"", "a child the job did not take never got the secret"


@pytest.mark.depsfree
def test_a_secret_over_the_bound_is_refused_before_any_start():
    """The secrets are written before ``spawn_child`` returns, while nobody reads the child's stderr yet: more than
    an empty pipe holds deadlocked a child that writes stderr first (70 kB hung). They are a few short tokens
    (Appendix 4 B1: the internal secret, the one-time key, the capture preamble; a 256-bit token is 43-64
    characters), so the bound is ``STDIN_MAX_BYTES``: 512, POSIX's least ``PIPE_BUF``, which an empty pipe takes
    in one write on every platform (the next test runs it with a child that writes first)."""
    assert spawn.STDIN_MAX_BYTES == 512
    if hasattr(os, "fpathconf"):
        read, write = os.pipe()
        try:
            assert spawn.STDIN_MAX_BYTES <= os.fpathconf(write, "PC_PIPE_BUF")
        finally:
            os.close(read)
            os.close(write)
    outcome = {}

    def start():
        try:
            spawn.spawn_child(spawn.python_argv("-c", WRITES_FIRST), stdin_lines=["s" * 70000])
        except ValueError as error:
            outcome["refused"] = str(error)
    starter = threading.Thread(target=start, daemon=True)
    starter.start()
    starter.join(CHANNEL_BOUND_S)
    assert not starter.is_alive(), "spawn_child wrote 70 kB into a pipe nobody read and never returned"
    assert outcome == {"refused": "the stdin lines take 70001 bytes, more than STDIN_MAX_BYTES (512)"}
    with pytest.raises(ValueError, match="more than STDIN_MAX_BYTES"):
        spawn.spawn_child(["no-such-program-is-started"], stdin_lines=["a" * 300, "b" * 211])


@pytest.mark.depsfree
def test_a_stdin_that_is_kept_takes_more_lines_until_the_parent_closes_it():
    """C5-06: the student's token goes to the sidecar whenever it changes. The first lines are out at once, not at the
    close."""
    code = "import sys\nfor line in sys.stdin: print(line.strip(), flush=True)"
    child = spawn.spawn_child(spawn.python_argv("-c", code), stdin_lines=["secret"], keep_stdin=True)

    def next_line() -> list:                                   # bounded: a line that stays here never comes
        said: list = []
        reader = threading.Thread(target=lambda: said.append(child.stdout.readline()), daemon=True)
        reader.start()
        reader.join(CHILD_TIMEOUT_S)
        return [line.strip() for line in said]
    try:
        assert next_line() == [b"secret"]
        child.stdin.write(b"later\n")
        child.stdin.flush()
        assert next_line() == [b"later"]
        child.stdin.close()
        assert child.wait(CHILD_TIMEOUT_S) == 0
    finally:
        child.kill()
        child.wait(CHILD_TIMEOUT_S)
        child.stdout.close()
        child.stderr.close()


# A child that writes 300 kB to stderr (more than any pipe holds) before it reads its stdin.
WRITES_FIRST = "import sys; sys.stderr.write('w' * 300000); sys.stderr.flush(); print(len(sys.stdin.readline()))"


@pytest.mark.depsfree
def test_spawn_child_closes_the_secret_pipe_itself():
    """The secret pipe is closed by ``spawn_child`` (the child sees its end at once) and released, never left to
    the collector: an unclosed pipe dropped by ``child.stdin = None`` would close too, but only in its finalizer,
    with an "unclosed file" ``ResourceWarning`` and on CPython's reference counting alone."""
    import gc
    import warnings

    gc.collect()                                # what an earlier test of this process left behind is not the pipe
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always", ResourceWarning)
        child = spawn.spawn_child(spawn.python_argv("-c", "import sys; print(len(sys.stdin.read()))"),
                                  stdin_lines=["secret"])
        gc.collect()
        out, _ = child.communicate(timeout=CHILD_TIMEOUT_S)
    assert child.stdin is None and out.split() == [b"7"]
    # A pipe is „unclosed file“; a socket another test's thread lets go of meanwhile says otherwise.
    unclosed = [str(w.message) for w in caught if issubclass(w.category, ResourceWarning)]
    assert [text for text in unclosed if text.startswith("unclosed file")] == []


@pytest.mark.depsfree
def test_secrets_at_the_bound_never_wait_for_a_child_that_writes_first():
    child = {}
    lines = ["a" * 200, "b" * 200, "c" * (spawn.STDIN_MAX_BYTES - 403)]          # 512 bytes with the newlines
    assert sum(len(line) + 1 for line in lines) == spawn.STDIN_MAX_BYTES
    starter = threading.Thread(target=lambda: child.setdefault("process", spawn.spawn_child(
        spawn.python_argv("-c", WRITES_FIRST), stdin_lines=lines)), daemon=True)
    starter.start()
    starter.join(CHANNEL_BOUND_S)
    assert not starter.is_alive(), "spawn_child blocked writing the secrets"
    out, err = child["process"].communicate(timeout=CHILD_TIMEOUT_S)
    assert child["process"].returncode == 0 and len(err) == 300000 and out.split() == [b"201"]


# The Windows leg's cases, by name: a depsfree test fails everywhere when one is dropped.
WINDOWS_CASES = ("test_no_console_window_belongs_to_the_child",
                 "test_a_child_is_in_the_parents_job_only_with_kill_on_close",
                 "test_killing_the_parent_ends_the_child_only_with_kill_on_close",
                 "test_the_job_kills_on_close_and_never_waits_on_an_error_dialog")


@pytest.mark.depsfree
def test_the_windows_cases_are_declared():
    tree = ast.parse(Path(__file__).read_text(encoding="utf-8"))
    marked = {node.name for node in tree.body if isinstance(node, ast.FunctionDef)
              and any(ast.unparse(d) == "pytest.mark.windows" for d in node.decorator_list)}
    assert marked == set(WINDOWS_CASES)


SLEEPER_PARENT = """
import json, os, sys, time
engine, result, kill_on_close = sys.argv[1], sys.argv[2], sys.argv[3] == "1"
sys.path.insert(0, engine)
from edubotics_proc import spawn
child = spawn.spawn_child(spawn.python_argv("-c", "import time; time.sleep(%(sleep)r)"), kill_on_close=kill_on_close)
with open(result + ".tmp", "w", encoding="utf-8") as fh:
    json.dump({"child_pid": child.pid}, fh)
os.replace(result + ".tmp", result)
time.sleep(%(sleep)r)
""" % {"sleep": CHILD_TIMEOUT_S}


def _start_sleeper_parent(tmp_path: Path, kill_on_close: bool):
    """A ``pythonw`` parent that started one sleeping child; answer the parent and the child's pid."""
    result = tmp_path / "result.json"
    parent = subprocess.Popen([_pythonw(), "-X", "utf8", "-I", "-c", SLEEPER_PARENT, str(ENGINE), str(result),
                               "1" if kill_on_close else "0"])
    end = time.monotonic() + CHILD_TIMEOUT_S
    while not result.exists():
        assert parent.poll() is None and time.monotonic() < end, "the parent wrote no child pid"
        time.sleep(0.05)
    return parent, json.loads(result.read_text(encoding="utf-8"))["child_pid"]


def _kernel32():
    import ctypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.restype = ctypes.c_void_p
    kernel32.OpenProcess.argtypes = (ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32)
    kernel32.WaitForSingleObject.argtypes = (ctypes.c_void_p, ctypes.c_uint32)
    kernel32.TerminateProcess.argtypes = (ctypes.c_void_p, ctypes.c_uint32)
    kernel32.CloseHandle.argtypes = (ctypes.c_void_p,)
    kernel32.IsProcessInJob.argtypes = (ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)
    return kernel32


def _alive(pid: int) -> bool:
    kernel32 = _kernel32()
    handle = kernel32.OpenProcess(0x00100000 | 0x1000, 0, pid)       # SYNCHRONIZE | PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return False
    try:
        return kernel32.WaitForSingleObject(handle, 0) == 0x102       # WAIT_TIMEOUT: still running
    finally:
        kernel32.CloseHandle(handle)


def _terminate(pid: int) -> None:
    kernel32 = _kernel32()
    handle = kernel32.OpenProcess(0x0001, 0, pid)                     # PROCESS_TERMINATE
    if handle:
        kernel32.TerminateProcess(handle, 1)
        kernel32.CloseHandle(handle)


@pytest.mark.windows
def test_the_job_kills_on_close_and_never_waits_on_an_error_dialog():
    """The real job (``QueryInformationJobObject``): kill-on-close, and die-on-unhandled-exception, so a crashing
    child ends instead of waiting on Windows Error Reporting's dialog (libuv sets both, ``src/win/process.c``)."""
    import ctypes

    child = spawn.spawn_child(spawn.python_argv("-c", "pass"))
    child.communicate(timeout=CHILD_TIMEOUT_S)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.QueryInformationJobObject.argtypes = (ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32,
                                                   ctypes.c_void_p)
    limits = jobs._types()[0]()
    assert kernel32.QueryInformationJobObject(jobs.job(), jobs.JOB_OBJECT_EXTENDED_LIMIT_INFORMATION,
                                              ctypes.byref(limits), ctypes.sizeof(limits), None), \
        ctypes.get_last_error()
    assert limits.BasicLimitInformation.LimitFlags == (jobs.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
                                                       | jobs.JOB_OBJECT_LIMIT_DIE_ON_UNHANDLED_EXCEPTION)


@pytest.mark.windows
def test_no_console_window_belongs_to_the_child(tmp_path):
    """No visible top-level window belongs to a child of a ``pythonw`` parent, watched for 3 s (``EnumWindows``; the
    child's own ``GetConsoleWindow`` is the first test's ``console_window``)."""
    import ctypes
    from ctypes import wintypes

    parent, child_pid = _start_sleeper_parent(tmp_path, True)
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    seen = []

    def visit(hwnd, _):
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value == child_pid and user32.IsWindowVisible(hwnd):
            seen.append(hwnd)
        return True
    callback = callback_type(visit)
    try:
        end = time.monotonic() + 3.0
        while time.monotonic() < end:
            user32.EnumWindows(callback, 0)
            time.sleep(0.2)
        assert _alive(child_pid)
        assert seen == []
    finally:
        parent.kill()
        _terminate(child_pid)


@pytest.mark.windows
def test_a_child_is_in_the_parents_job_only_with_kill_on_close():
    import ctypes

    kernel32 = _kernel32()
    for kill_on_close in (True, False):
        child = spawn.spawn_child(spawn.python_argv("-c", "import time; time.sleep(30)"), kill_on_close=kill_on_close)
        try:
            in_job = ctypes.c_int()
            assert kernel32.IsProcessInJob(int(child._handle), jobs.job(), ctypes.byref(in_job))
            assert bool(in_job.value) is kill_on_close
        finally:
            child.kill()
            child.communicate(timeout=CHILD_TIMEOUT_S)


@pytest.mark.windows
@pytest.mark.parametrize("kill_on_close", [True, False])
def test_killing_the_parent_ends_the_child_only_with_kill_on_close(tmp_path, kill_on_close):
    """The Job is the backstop one level down: a parent killed without running its stop takes the children it
    started with ``kill_on_close`` along at once; the host's ``False`` for the station leaves the child alive."""
    parent, child_pid = _start_sleeper_parent(tmp_path, kill_on_close)
    try:
        assert _alive(child_pid)
        parent.kill()
        parent.wait(CHILD_TIMEOUT_S)
        end = time.monotonic() + 10.0
        while _alive(child_pid) and time.monotonic() < end:
            time.sleep(0.1)
        if kill_on_close:
            assert not _alive(child_pid), "the child outlived its killed parent"
        else:
            time.sleep(2.0)
            assert _alive(child_pid), "a child started without kill_on_close ended with its parent"
    finally:
        _terminate(child_pid)


# --- the AST fence ------------------------------------------------------------------------------------------------

FENCED_ROOTS = ("native/engine", "native/capture", "native/host", "native/sandbox")
SPAWN_MODULE = "native/engine/edubotics_proc/spawn.py"
# The start of a student's program (C6-03): its container and its job are attributes ``subprocess`` cannot carry. The one
# start in it is ``CreateProcessW``; the rest are the handles, the wait and the quoting ``_winapi`` and ``subprocess`` lend.
SANDBOX_SPAWN_MODULE = "native/sandbox/edubotics_sandbox/win_spawn.py"
SANDBOX_SPAWN_USES = {"CreateProcessW", "subprocess.list2cmdline", *(f"_winapi.{name}" for name in (
    "CloseHandle", "CreateFile", "CreatePipe", "GENERIC_READ", "GENERIC_WRITE", "GetExitCodeProcess", "INFINITE", "NULL",
    "OPEN_EXISTING", "WAIT_TIMEOUT", "WaitForSingleObject"))}
# Staged into the students' own Python (stage_sandbox.py) and imported by no native process: it renames pipes.
SANDBOX_SITE_MODULE = "native/sandbox/edubotics_sandbox/sitecustomize.py"
SANDBOX_SITE_USES = {f"_winapi.{name}" for name in ("CreateFile", "CreateNamedPipe", "WaitNamedPipe")}
# The one way a link leaves the app's window (C4-12): Windows finds the program, for an address or a file of the app that
# ``target_of`` let through. No child of ours comes of it, and none could: which program it is, is the account's to say.
HOST_LINKS_MODULE = "native/host/edubotics_host/external_links.py"
# Every way the standard library starts a process (a call of one of these, through any import or alias).
# What starts a process (A4 B1.3's fence, fail closed). The modules whose purpose is a process: every name of
# them is a start, and the module itself handed on is one, but for the few that only name a constant, a type, a
# pipe end or the children already running (each with its reason).
START_MODULES = ("subprocess", "multiprocessing", "_winapi", "_posixsubprocess", "pty", "webbrowser",
                 "concurrent.futures.process")
NOT_STARTS = frozenset({
    "subprocess.PIPE", "subprocess.DEVNULL", "subprocess.STDOUT",      # constants of a Popen call
    "subprocess.STARTUPINFO",                                          # a structure handed to Popen
    "subprocess.TimeoutExpired", "subprocess.CalledProcessError", "subprocess.SubprocessError",   # exceptions
    "multiprocessing.Pipe",                     # two connected pipe ends (the control channel), no process
    "multiprocessing.connection",               # the module of those pipe ends (its names: the prefix below)
    "multiprocessing.active_children",          # the children already running (the robot tier ends them)
    "_winapi.PeekNamedPipe",                    # peeks into a pipe end (the channel's Windows probe)
})
NOT_START_PREFIXES = ("multiprocessing.connection.",)
# In modules with many harmless names, the starts by name: os's, asyncio's and concurrent.futures' process pool.
START_NAMES = frozenset({
    "os.system", "os.popen", "os.startfile", "asyncio.create_subprocess_exec", "asyncio.create_subprocess_shell",
    "asyncio.subprocess.create_subprocess_exec", "asyncio.subprocess.create_subprocess_shell",
    "concurrent.futures.ProcessPoolExecutor",
})
START_PREFIXES = ("os.exec", "os.spawn", "os.fork", "os.posix_spawn")
# By name on any receiver: Win32's and ntdll's starts reached through ctypes (``kernel32.CreateProcessW``) and an
# event loop's own. libc's (``fork``, ``system``, ``posix_spawn``) share their names with harmless functions
# (``platform.system``) and stay unseen.
START_ATTRIBUTES = ("CreateProcess", "ShellExecute", "WinExec", "NtCreateProcess", "NtCreateUserProcess",
                    "ZwCreateProcess", "ZwCreateUserProcess", "RtlCreateUserProcess", "subprocess_exec",
                    "subprocess_shell", "_make_subprocess_transport")
PROCESS_MODULES = ("subprocess", "os", "multiprocessing", "pty", "asyncio", "_winapi", "_posixsubprocess",
                   "concurrent", "webbrowser")


def _is_start(origin: str) -> bool:
    if origin in NOT_STARTS or origin.startswith(NOT_START_PREFIXES):
        return False
    return (any(origin == module or origin.startswith(module + ".") for module in START_MODULES)
            or origin in START_NAMES or origin.startswith(START_PREFIXES))


def _annotation_nodes(tree: ast.AST) -> set:
    found = set()
    for node in ast.walk(tree):
        roots = []
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            arguments = node.args
            roots = [node.returns, *(a.annotation for a in (*arguments.posonlyargs, *arguments.args,
                                                            *arguments.kwonlyargs, arguments.vararg,
                                                            arguments.kwarg) if a is not None)]
        elif isinstance(node, ast.AnnAssign):
            roots = [node.annotation]
        for root in roots:
            if root is not None:
                found |= {id(n) for n in ast.walk(root)}
    return found


def process_starts(source: str) -> list[str]:
    """``line: name`` of every reference in ``source`` to something that starts a process - called, handed on or
    subclassed (a base class is a reference too), through any alias ``ast_fence.Names`` resolves - and of every
    form it cannot resolve (``ast_fence.unresolvable`` over ``PROCESS_MODULES``), in source order. Annotations name
    types, never start anything, and are skipped."""
    tree = ast.parse(source)
    names = ast_fence.Names(tree)
    skipped = _annotation_nodes(tree) | {id(node.value) for node in ast.walk(tree) if isinstance(node, ast.Attribute)}
    found = []
    for node in ast.walk(tree):
        if id(node) in skipped or not isinstance(node, (ast.Name, ast.Attribute, ast.Subscript, ast.Call)):
            continue                                    # the outermost part of a dotted name is judged
        hits = sorted(origin for origin in names.origins(node) if _is_start(origin))
        attribute = node.attr if isinstance(node, ast.Attribute) else ""
        if isinstance(node, ast.Call) and "getattr" in names.origins(node.func) and len(node.args) > 1 \
                and isinstance(node.args[1], ast.Constant) and isinstance(node.args[1].value, str):
            attribute = node.args[1].value
        if attribute.startswith(START_ATTRIBUTES):
            hits.append(attribute)
        if hits:
            found.append((node.lineno, node.col_offset, f"{node.lineno}: {hits[0]}"))
    for node, form in ast_fence.unresolvable(tree, names, PROCESS_MODULES):
        found.append((node.lineno, node.col_offset, f"{node.lineno}: {form}"))
    return [text for _, _, text in sorted(set(found))]


# Each way of starting a process, one per line; the starts are lines 8 and 9 (an alias bound to a start, the
# module obtained by name: each already a reference), 10-38, 41 (multiprocessing's thread-backed dummy: no engine
# module needs it, so it is not allowed), 43-48 (multiprocessing's and subprocess' internals, the module handed
# on, a Queue, whose semaphores start the resource tracker), 50 and 51; lines 39, 40 and 49 name no start.
START_FORMS = """\
import subprocess, os, multiprocessing as mp, asyncio, importlib, pty, sys, threading, webbrowser
import concurrent.futures
from subprocess import Popen as Starter
from multiprocessing import Process, get_context
from multiprocessing.context import SpawnProcess
import ctypes
kernel32 = ctypes.WinDLL("kernel32")
runner = subprocess.run
module = importlib.import_module("subprocess")
subprocess.run(["x"])
Starter(["x"])
os.system("x")
os.posix_spawn("x", [], {})
os.execv("x", ["x"])
os.forkpty()
mp.Process(target=print)
Process(target=print)
get_context("spawn")
concurrent.futures.ProcessPoolExecutor()
asyncio.create_subprocess_exec("x")
kernel32.CreateProcessW(None)
getattr(kernel32, "CreateProcessW")(None)
runner(["x"])
module.Popen(["x"])
getattr(subprocess, "Popen")(["x"])
__import__("subprocess").check_output(["x"])
sys.modules["subprocess"].call(["x"])
threading.Thread(target=os.system, args=("x",))
class Child(Process): pass
class Spawned(SpawnProcess): pass
class Piped(subprocess.Popen): pass
pty.fork()
mp.Manager()
asyncio.get_event_loop().subprocess_exec(None, "x")
webbrowser.open("https://example.invalid")
getattr(subprocess, name)(["x"])
importlib.import_module(name).run(["x"])
eval("subprocess.run(['x'])")
subprocess.PIPE
os.path.join("a", "b")
mp.dummy.Pool()
from multiprocessing.popen_spawn_posix import Popen as Internal
Internal(None)
mp.util.spawnv_passfds("x", ["x"], ())
mp.forkserver.ensure_running()
subprocess._fork_exec
handed_on = subprocess
mp.Queue()
subprocess.PIPE, subprocess.TimeoutExpired, mp.Pipe(), mp.connection.wait([]), mp.active_children()
asyncio.get_event_loop()._make_subprocess_transport(None, None, False, None, None, None, 0)
ctypes.WinDLL("ntdll").NtCreateUserProcess(None)
"""
START_FORM_LINES = [*range(8, 39), 41, *range(43, 49), 50, 51]


@pytest.mark.depsfree
def test_the_fence_sees_every_way_to_start_a_process():
    found = process_starts(START_FORMS)
    assert sorted({int(line.split(": ")[0]) for line in found}) == START_FORM_LINES, found
    annotated = "import subprocess\ndef f(child: subprocess.Popen) -> subprocess.Popen:\n    x: subprocess.Popen\n"
    assert process_starts(annotated) == []


@pytest.mark.depsfree
def test_spawn_child_is_the_only_process_start_of_the_native_processes():
    """Appendix 4 B1.3: the host, the station, the robot tier and the sandbox broker start a process through
    ``spawn_child`` only (the server package's own three workers start through its ``platform_compat``), and the broker
    a student's program through ``win_spawn``."""
    roots = [REPO / root for root in FENCED_ROOTS if (REPO / root).is_dir()]
    assert REPO / "native" / "engine" in roots
    starts = {}
    for root in roots:
        for path in sorted(root.rglob("*.py")):
            found = process_starts(path.read_text(encoding="utf-8"))
            if found:
                starts[path.relative_to(REPO).as_posix()] = found
    assert set(starts) == {SPAWN_MODULE, SANDBOX_SPAWN_MODULE, SANDBOX_SITE_MODULE, HOST_LINKS_MODULE}, starts
    assert [line.split(": ")[1] for line in starts[HOST_LINKS_MODULE]] == ["os.startfile"]
    assert {line.split(": ")[1] for line in starts[SANDBOX_SITE_MODULE]} == SANDBOX_SITE_USES
    contained = [line.split(": ")[1] for line in starts[SANDBOX_SPAWN_MODULE]]
    assert set(contained) == SANDBOX_SPAWN_USES and contained.count("CreateProcessW") == 1, contained
    assert [line.split(": ")[1] for line in starts[SPAWN_MODULE]] == ["subprocess.Popen", "subprocess.Popen"]
