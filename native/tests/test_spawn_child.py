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
import json
import os
from pathlib import Path
import subprocess
import sys
import textwrap
import threading
import time

import pytest

REPO = Path(__file__).resolve().parents[2]
ENGINE = REPO / "native" / "engine"
sys.path.insert(0, str(ENGINE))
from edubotics_proc import channel, jobs, spawn  # noqa: E402

# A parent and its child took 0.3 s on a workstation; a 2-vCPU Windows runner as a standard user is far slower.
CHILD_TIMEOUT_S = 120
# An in-process channel round took milliseconds; a regression that blocks fails at this bound instead of hanging.
CHANNEL_BOUND_S = 10
CANARY = b"edubotics-canary-not-for-the-child"

# The child: reports what it got on its control channel, prints one line, ends at the channel's end.
CHILD = """
import json, os, sys
sys.path.insert(0, sys.argv[1])
control, canary = int(sys.argv[2]), int(sys.argv[3])
secret = sys.stdin.readline().rstrip("\\n")
report = {"stdout": sys.stdout is not None, "stderr": sys.stderr is not None, "stdin_then_eof": sys.stdin.read() == "",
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
    assert out["stdout"] == "bye\n" and out["exit"] == 0, out["stderr"]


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
    """Without ``inherit_handles`` a child gets the three standard handles and nothing else, also when the parent holds an
    inheritable one (on POSIX ``pass_fds`` makes ``close_fds`` true only when a descriptor is passed)."""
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


@pytest.mark.depsfree
def test_the_channel_carries_json_lines_both_ways_and_ends_at_the_other_ends_close():
    parent, child_end = channel.pair()
    child = channel.Channel(child_end._connection)
    parent.send("shutdown", reason="window_closed")
    child.send("ready", internal_port=None, ingest_port=None, note="Grüße")
    assert next(child.lines()) == b'{"event": "shutdown", "reason": "window_closed"}\n'
    assert parent.receive(5.0) == {"event": "ready", "internal_port": None, "ingest_port": None, "note": "Grüße"}
    assert parent.receive(0.05) is None
    parent.close()
    assert list(child.lines()) == []                                  # the end of the stream: the parent is gone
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


@pytest.mark.depsfree
def test_the_job_structures_have_windows_layout():
    """``JOBOBJECT_EXTENDED_LIMIT_INFORMATION`` is 144 bytes with ``LimitFlags`` at 16 and ``IoInfo`` at 64, and
    ``THREADENTRY32`` 28 bytes, on 64-bit Windows; the structures use Windows' widths, so every platform checks them."""
    import ctypes

    assert ctypes.sizeof(ctypes.c_void_p) == 8
    extended, thread_entry = jobs._types()
    basic = dict(extended._fields_)["BasicLimitInformation"]
    assert ctypes.sizeof(extended) == 144 and ctypes.sizeof(thread_entry) == 28
    assert extended.IoInfo.offset == 64 and basic.LimitFlags.offset == 16


# The Windows leg's cases, by name: a depsfree test fails everywhere when one is dropped.
WINDOWS_CASES = ("test_no_console_window_belongs_to_the_child",
                 "test_a_child_is_in_the_parents_job_only_with_kill_on_close",
                 "test_killing_the_parent_ends_the_child_only_with_kill_on_close")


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
# Every way the standard library starts a process (a call of one of these, through any import or alias).
PROCESS_STARTS = frozenset({
    *(f"subprocess.{name}" for name in ("Popen", "run", "call", "check_call", "check_output", "getoutput",
                                        "getstatusoutput")),
    *(f"os.{name}" for name in ("system", "popen", "fork", "forkpty", "startfile", "posix_spawn", "posix_spawnp",
                                "spawnl", "spawnle", "spawnlp", "spawnlpe", "spawnv", "spawnve", "spawnvp", "spawnvpe",
                                "execl", "execle", "execlp", "execlpe", "execv", "execve", "execvp", "execvpe")),
    "multiprocessing.Process", "multiprocessing.Pool", "multiprocessing.get_context", "multiprocessing.pool.Pool",
    "multiprocessing.context.Process", "concurrent.futures.ProcessPoolExecutor",
    "concurrent.futures.process.ProcessPoolExecutor", "asyncio.create_subprocess_exec",
    "asyncio.create_subprocess_shell", "pty.spawn", "_winapi.CreateProcess",
})
# Win32 process starts reached through ctypes (``kernel32.CreateProcessW(...)``).
WIN32_STARTS = ("CreateProcess", "ShellExecute", "WinExec")


def process_starts(source: str) -> list[str]:
    """``line: name`` of every call in ``source`` that starts a process, in source order."""
    tree = ast.parse(source)
    aliases = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                aliases[alias.asname or alias.name.split(".")[0]] = alias.name if alias.asname else alias.name.split(
                    ".")[0]
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            for alias in node.names:
                aliases[alias.asname or alias.name] = f"{node.module}.{alias.name}"

    def dotted(node):
        if isinstance(node, ast.Name):
            return aliases.get(node.id, node.id)
        if isinstance(node, ast.Attribute):
            base = dotted(node.value)
            return None if base is None else f"{base}.{node.attr}"
        return None
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        name = dotted(node.func)
        attribute = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")
        if name in PROCESS_STARTS or attribute.startswith(WIN32_STARTS):
            found.append((node.lineno, node.col_offset, f"{node.lineno}: {name or attribute}"))
    return [text for _, _, text in sorted(found)]


@pytest.mark.depsfree
def test_the_fence_sees_every_way_to_start_a_process():
    source = textwrap.dedent("""
        import subprocess, os, multiprocessing as mp, asyncio
        import concurrent.futures
        from subprocess import Popen as Starter
        from multiprocessing import Process, get_context
        import ctypes
        subprocess.run(["x"])
        Starter(["x"])
        os.system("x")
        os.posix_spawn("x", [], {})
        mp.Process(target=print)
        Process(target=print)
        get_context("spawn").Process(target=print)
        concurrent.futures.ProcessPoolExecutor()
        asyncio.create_subprocess_exec("x")
        ctypes.WinDLL("kernel32").CreateProcessW(None)
        subprocess.PIPE
        os.path.join("a", "b")
    """)
    assert [line.split(": ")[1] for line in process_starts(source)] == [
        "subprocess.run", "subprocess.Popen", "os.system", "os.posix_spawn", "multiprocessing.Process",
        "multiprocessing.Process", "multiprocessing.get_context", "concurrent.futures.ProcessPoolExecutor",
        "asyncio.create_subprocess_exec", "CreateProcessW"]


@pytest.mark.depsfree
def test_spawn_child_is_the_only_process_start_of_the_native_processes():
    """Appendix 4 B1.3: the host, the station, the robot tier and the sandbox broker start a process through
    ``spawn_child`` only (the server package's own three workers are C5-05's)."""
    roots = [REPO / root for root in FENCED_ROOTS if (REPO / root).is_dir()]
    assert REPO / "native" / "engine" in roots
    starts = {}
    for root in roots:
        for path in sorted(root.rglob("*.py")):
            found = process_starts(path.read_text(encoding="utf-8"))
            if found:
                starts[path.relative_to(REPO).as_posix()] = found
    assert set(starts) == {SPAWN_MODULE}, starts
    assert [line.split(": ")[1] for line in starts[SPAWN_MODULE]] == ["subprocess.Popen", "subprocess.Popen"]
