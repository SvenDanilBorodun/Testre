# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""AppContainer plumbing of the sandbox spikes (spec B, B05): the profile, its SID, the ACL grants,
the per-run layout and the contained process.

* ``create_profile`` / ``delete_profile``: ``CreateAppContainerProfile`` for ONE fixed name (spec C,
  C6-03: the package SID is a pure function of the name, so every account derives the same SID), or
  ``DeriveAppContainerSidFromAppContainerName`` when the profile already exists. A standard user may
  create one: that it works as one is part of S1.
* ``grant``: ``icacls <path> /grant *<SID>:(OI)(CI)<rights>`` on a directory THIS user created and so
  owns (a standard user may change the DACL of what it owns, never of the harness's runtime).
* ``prepare_runtime``: the running interpreter (the pinned python-build-standalone) copied once into
  ``<work>/sandbox/runtime`` AFTER the package SID was granted read and execute there (the files
  inherit the grant) — the per-user layout spec C's C6-03 proves for the product.
* ``spawn``: ``CreateProcessW`` with ``PROC_THREAD_ATTRIBUTE_SECURITY_CAPABILITIES`` (and, for an LPAC,
  the all-application-packages opt-out), ``PROC_THREAD_ATTRIBUTE_HANDLE_LIST`` with exactly the child's
  standard handles, optionally the Win32k lockdown mitigation; created SUSPENDED, assigned to a job,
  resumed (``CREATE_NO_WINDOW``, ``STARTF_USESTDHANDLES``, a sorted Unicode environment block).

These are spike results, never the product's rules (revision 7, seam SB2). Everything Win32 runs on
Windows only; the pure helpers (the command line, the environment block, the grant argument) are held by
the tests off Windows, and so is ``spawn``'s sequence, against a recording stand-in of the Win32 API.
"""

from __future__ import annotations

import ctypes
import os
import shutil
import subprocess
import sys
import threading
import time

import eb_spike_sandbox

win32 = eb_spike_sandbox.load("win32")

PROFILE_NAME = "EduBotics.Spike.Sandbox"
PROFILE_DISPLAY = "EduBotics spike sandbox"
# ALL APPLICATION PACKAGES: the decided fix of S1 grants it too when the package SID alone does not
# let python.exe start (appendix proofs §3.3).
ALL_APPLICATION_PACKAGES = "S-1-15-2-1"
RIGHTS = ("RX", "M")


def grant_argument(sid, rights):
    """The ``icacls /grant`` argument: inheritable to files and folders below."""
    if rights not in RIGHTS:
        raise ValueError(f"rights {rights!r} not one of {RIGHTS}")
    if not sid.startswith("S-1-"):
        raise ValueError(f"not a SID: {sid!r}")
    return f"*{sid}:(OI)(CI){rights}"


def grant(path, sid, rights, timeout_s=600):
    """Grant ``rights`` to ``sid`` on ``path`` (a directory this user owns). (ok, detail)."""
    cmd = ["icacls", path, "/grant", grant_argument(sid, rights), "/Q"]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=timeout_s)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, f"{type(exc).__name__}: {exc}"
    text = (proc.stdout + proc.stderr).strip().splitlines()
    return proc.returncode == 0, f"icacls rc {proc.returncode}: {text[-1] if text else ''}"[:300]


def command_line(argv):
    """The Win32 command line of ``argv`` (MSVCRT quoting, as ``subprocess``)."""
    return subprocess.list2cmdline([str(a) for a in argv])


def environment_block(env):
    """A ``CREATE_UNICODE_ENVIRONMENT`` block: ``NAME=value`` entries sorted case-insensitively (Windows
    expects the order), each NUL-terminated, the block ended by one more NUL."""
    for key, value in env.items():
        if not key or "=" in key or "\0" in key or "\0" in str(value):
            raise ValueError(f"bad environment entry {key!r}")
    entries = [f"{k}={v}" for k, v in sorted(env.items(), key=lambda kv: kv[0].upper())]
    return "\0".join(entries) + "\0\0"


# The seven names every contained child got in sandbox run 48867783949 (2026-12-11): CreateProcessW refused
# every one of those starts with Win32 error 203 (ERROR_ENVVAR_NOT_FOUND), with and without the runtime
# grants, while the same spawn() started every plain process. An AppContainer child built from an explicit
# environment block needs LOCALAPPDATA in it. S1 starts one child with exactly these names, expecting 203
# again (``start_without_local_appdata``): the proof of the cause.
ENV_NAMES_WITHOUT_LOCAL_APPDATA = ("SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "COMSPEC", "PATH", "TEMP", "TMP")


def local_appdata_folder():  # pragma: no cover - Windows only
    """The broker's own LocalAppData (``FOLDERID_LocalAppData``), never read from the environment (a
    scheduled task's or a school PC's environment may lack it or point elsewhere)."""
    return win32.known_folder(win32.FOLDERID_LOCAL_APPDATA)


def contained_env_without_local_appdata(run_dir):
    """The seven-name block of run 48867783949 (S1's control start, which must fail with 203)."""
    root = os.environ.get("SYSTEMROOT", r"C:\Windows")
    return {
        "SYSTEMROOT": root,
        "WINDIR": root,
        "SYSTEMDRIVE": os.environ.get("SYSTEMDRIVE", "C:"),
        "COMSPEC": os.path.join(root, "System32", "cmd.exe"),
        "PATH": os.path.join(root, "System32") + ";" + root,
        "TEMP": run_dir,
        "TMP": run_dir,
    }


def contained_env(run_dir, extra=None, local_appdata=None):
    """What a contained child gets: the Windows names a process needs, TEMP / TMP in its run directory
    (spec C, C6-03 item 6) and LOCALAPPDATA — the broker's own (``local_appdata``, else
    ``FOLDERID_LocalAppData``), without which CreateProcessW refuses the AppContainer child with
    ERROR_ENVVAR_NOT_FOUND (203). Reports say Windows then replaces LOCALAPPDATA, TEMP and TMP with the
    container's own folder; S1 records what the child sees (``contained_environment``). Nothing of the
    user's environment beyond that."""
    env = contained_env_without_local_appdata(run_dir)
    env["LOCALAPPDATA"] = local_appdata if local_appdata is not None else local_appdata_folder()
    env.update(extra or {})
    return env


# ---------------------------------------------------------------------------------------------
# The profile
# ---------------------------------------------------------------------------------------------

def _sid_text(psid):  # pragma: no cover - Windows only
    text = ctypes.c_void_p()
    win32.check(win32.api().ConvertSidToStringSidW(psid, ctypes.byref(text)), "ConvertSidToStringSidW")
    return win32.wide_string_at(text)


def create_profile(name=PROFILE_NAME):  # pragma: no cover - Windows only
    """(package SID text, how): ``created``, or ``reused`` when it already existed."""
    w = win32.api()
    psid = win32.PSID()
    hr = w.CreateAppContainerProfile(name, PROFILE_DISPLAY, PROFILE_DISPLAY, None, 0, ctypes.byref(psid))
    how = "created"
    if (hr & 0xFFFFFFFF) == win32.E_ALREADY_EXISTS:
        hr = w.DeriveAppContainerSidFromAppContainerName(name, ctypes.byref(psid))
        how = "reused"
    if hr != 0:
        raise OSError(f"CreateAppContainerProfile/Derive... returned 0x{hr & 0xFFFFFFFF:08x}")
    try:
        return _sid_text(psid), how
    finally:
        w.FreeSid(psid)


def delete_profile(name=PROFILE_NAME):  # pragma: no cover - Windows only
    hr = win32.api().DeleteAppContainerProfile(name)
    return "deleted" if hr == 0 else f"0x{hr & 0xFFFFFFFF:08x}"


def named_object_path(sid_text):  # pragma: no cover - Windows only
    """``GetAppContainerNamedObjectPath``'s answer for the package SID, without the outer backslashes: the
    container's named-object directory without its session part, ``AppContainerNamedObjects\\<SID>`` (S1
    records the answer, ``named_object_path``). A pipe is created under it with the session prefix,
    ``\\\\.\\pipe\\Sessions\\<n>\\<answer>\\<name>``, which ``pipes.container_paths`` adds unless the answer
    already carries one, and the container opens it as ``\\\\.\\pipe\\LOCAL\\<name>`` (spec C, C6-02)."""
    w = win32.api()
    psid = win32.sid_from_string(sid_text)
    try:
        buf = ctypes.create_unicode_buffer(1024)
        got = win32.ULONG(0)
        win32.check(w.GetAppContainerNamedObjectPath(None, psid, 1024, buf, ctypes.byref(got)),
                    "GetAppContainerNamedObjectPath")
        return buf.value.strip("\\")
    finally:
        win32.free_local(psid)


# ---------------------------------------------------------------------------------------------
# The per-run layout
# ---------------------------------------------------------------------------------------------

def sandbox_dir(work):
    return os.path.join(work, "sandbox")


def runtime_python(runtime_dir):
    return os.path.join(runtime_dir, "python.exe" if win32.IS_WINDOWS else os.path.join("bin", "python3"))


def prepare_runtime(work, sid, log=None):  # pragma: no cover - Windows only
    """The interpreter copied into ``<work>/sandbox/runtime`` with the package SID's RX grant inherited.
    Returns (python.exe, detail). Reused when a spike of this run already made it."""
    target = os.path.join(sandbox_dir(work), "runtime")
    python = runtime_python(target)
    marker = os.path.join(target, ".eb-spike-complete")
    if os.path.isfile(marker):
        return python, "reused"
    if os.path.isdir(target):
        shutil.rmtree(target, ignore_errors=True)
    os.makedirs(target)
    ok, detail = grant(target, sid, "RX")
    if not ok:
        raise OSError(f"grant on the runtime folder: {detail}")
    started = time.monotonic()
    source = sys.base_prefix
    for entry in os.listdir(source):
        src, dst = os.path.join(source, entry), os.path.join(target, entry)
        if entry.lower() in ("lib",):
            shutil.copytree(src, dst, ignore=shutil.ignore_patterns("site-packages", "__pycache__", "test",
                                                                     "idlelib", "tkinter", "turtledemo"))
        elif os.path.isdir(src):
            if entry.lower() in ("dlls",):
                shutil.copytree(src, dst)
        elif entry.lower().endswith((".exe", ".dll", ".pyd", "._pth", ".txt", ".cfg")):
            shutil.copy2(src, dst)
    with open(marker, "w", encoding="utf-8") as fh:
        fh.write(source + "\n")
    if log:
        log.line(f"runtime copied from {source} in {time.monotonic() - started:.1f} s")
    return python, f"copied in {time.monotonic() - started:.1f} s"


def new_run_dir(work, name, sid):  # pragma: no cover - Windows only
    """A fresh directory the package SID may modify (``M``, inherited)."""
    path = os.path.join(sandbox_dir(work), "runs", name)
    if os.path.isdir(path):
        shutil.rmtree(path, ignore_errors=True)
    os.makedirs(path)
    ok, detail = grant(path, sid, "M")
    if not ok:
        raise OSError(f"grant on the run folder: {detail}")
    return path


# ---------------------------------------------------------------------------------------------
# The contained process
# ---------------------------------------------------------------------------------------------

class Contained:
    """A process started by ``spawn``: its handles, its pid, its captured output."""

    def __init__(self, pi, out_reader, err_reader, started):
        self.pi = pi
        self.pid = pi.dwProcessId
        self.out = out_reader
        self.err = err_reader
        self.started = started

    def wait(self, timeout_s):  # pragma: no cover - Windows only
        """The exit code, or None when it still runs after ``timeout_s``."""
        w = win32.api()
        ms = win32.INFINITE if timeout_s is None else max(0, int(timeout_s * 1000))
        if w.WaitForSingleObject(self.pi.hProcess, ms) != win32.WAIT_OBJECT_0:
            return None
        code = win32.DWORD(0)
        w.GetExitCodeProcess(self.pi.hProcess, ctypes.byref(code))
        return code.value

    def kill(self):
        win32.api().TerminateProcess(self.pi.hProcess, 9)

    def close(self):
        w = win32.api()
        for h in (self.pi.hProcess, self.pi.hThread):
            if h:
                w.CloseHandle(h)
        self.pi.hProcess = self.pi.hThread = None


class _Reader(threading.Thread):
    """Reads one pipe end to EOF; remembers when the first line arrived."""

    def __init__(self, fd):
        super().__init__(daemon=True)
        self.fd = fd
        self.chunks = []
        self.first_line_at = None

    def run(self):
        with open(self.fd, "rb", closefd=True) as fh:
            while True:
                data = fh.read1(65536) if hasattr(fh, "read1") else fh.read(65536)
                if not data:
                    return
                if self.first_line_at is None and b"\n" in data:
                    self.first_line_at = time.perf_counter()
                self.chunks.append(data)

    def text(self):
        return b"".join(self.chunks).decode("utf-8", "replace")


def _pipe_pair():  # pragma: no cover - Windows only
    """(parent read fd, child write HANDLE): the write end inheritable, the read end not."""
    import _winapi
    import msvcrt
    r, w = _winapi.CreatePipe(None, 0)
    os.set_handle_inheritable(w, True)
    return msvcrt.open_osfhandle(r, os.O_RDONLY), w


def spawn(argv, *, cwd, env, sid=None, lpac=False, job=None, win32k_lockdown=False):
    """Start ``argv`` suspended (in the AppContainer of ``sid`` when given), assign it to ``job``, resume
    it. stdout and stderr go to pipes the caller reads through the returned ``Contained``."""
    w = win32.api()
    read_fds, write_handles = [], []        # every pipe end is closed again unless the child was created
    attr_buf = psid = None
    created = False
    try:
        for _ in range(2):
            fd, handle = _pipe_pair()
            read_fds.append(fd)
            write_handles.append(handle)
        (out_fd, err_fd), (out_w, err_w) = read_fds, write_handles
        handles = (win32.HANDLE * 2)(out_w, err_w)

        count = 1 + (1 if sid else 0) + (1 if lpac else 0) + (1 if win32k_lockdown else 0)
        size = win32.SIZE_T(0)
        w.InitializeProcThreadAttributeList(None, count, 0, ctypes.byref(size))
        buf = ctypes.create_string_buffer(size.value)
        win32.check(w.InitializeProcThreadAttributeList(buf, count, 0, ctypes.byref(size)),
                    "InitializeProcThreadAttributeList")
        attr_buf = buf
        keep = [handles]
        win32.check(w.UpdateProcThreadAttribute(attr_buf, 0, win32.PROC_THREAD_ATTRIBUTE_HANDLE_LIST,
                                                handles, ctypes.sizeof(handles), None, None),
                    "UpdateProcThreadAttribute(HANDLE_LIST)")
        if sid:
            psid = win32.sid_from_string(sid)
            caps = win32.SECURITY_CAPABILITIES(psid, None, 0, 0)
            keep.append(caps)
            win32.check(w.UpdateProcThreadAttribute(attr_buf, 0, win32.PROC_THREAD_ATTRIBUTE_SECURITY_CAPABILITIES,
                                                    ctypes.byref(caps), ctypes.sizeof(caps), None, None),
                        "UpdateProcThreadAttribute(SECURITY_CAPABILITIES)")
        if lpac:
            policy = win32.DWORD(win32.PROCESS_CREATION_ALL_APPLICATION_PACKAGES_OPT_OUT)
            keep.append(policy)
            win32.check(w.UpdateProcThreadAttribute(attr_buf, 0,
                                                    win32.PROC_THREAD_ATTRIBUTE_ALL_APPLICATION_PACKAGES_POLICY,
                                                    ctypes.byref(policy), ctypes.sizeof(policy), None, None),
                        "UpdateProcThreadAttribute(ALL_APPLICATION_PACKAGES_POLICY)")
        if win32k_lockdown:
            mitigation = win32.DWORD64(win32.PROCESS_CREATION_MITIGATION_POLICY_WIN32K_SYSTEM_CALL_DISABLE_ALWAYS_ON)
            keep.append(mitigation)
            win32.check(w.UpdateProcThreadAttribute(attr_buf, 0, win32.PROC_THREAD_ATTRIBUTE_MITIGATION_POLICY,
                                                    ctypes.byref(mitigation), ctypes.sizeof(mitigation), None,
                                                    None),
                        "UpdateProcThreadAttribute(MITIGATION_POLICY)")
        si = win32.STARTUPINFOEXW()
        si.StartupInfo.cb = ctypes.sizeof(si)
        si.StartupInfo.dwFlags = win32.STARTF_USESTDHANDLES
        si.StartupInfo.hStdInput = None
        si.StartupInfo.hStdOutput = out_w
        si.StartupInfo.hStdError = err_w
        si.lpAttributeList = ctypes.cast(attr_buf, ctypes.c_void_p)
        pi = win32.PROCESS_INFORMATION()
        cmd = ctypes.create_unicode_buffer(command_line(argv))
        block = ctypes.create_unicode_buffer(environment_block(env))
        flags = (win32.EXTENDED_STARTUPINFO_PRESENT | win32.CREATE_SUSPENDED | win32.CREATE_UNICODE_ENVIRONMENT
                 | win32.CREATE_NO_WINDOW)
        started = time.perf_counter()
        ok = w.CreateProcessW(None, cmd, None, None, True, flags, block, cwd, ctypes.byref(si), ctypes.byref(pi))
        if not ok:
            err = win32.last_error()
            raise ctypes.WinError(err, f"CreateProcessW failed (Win32 error {err})")
        created = True
    finally:
        if attr_buf is not None:
            w.DeleteProcThreadAttributeList(attr_buf)
        if psid:
            win32.free_local(psid)
        if write_handles:
            import _winapi
            for handle in write_handles:          # the child holds its own copies now
                _winapi.CloseHandle(handle)
        if not created:
            for fd in read_fds:
                os.close(fd)
    proc = Contained(pi, _Reader(out_fd), _Reader(err_fd), started)
    proc.out.start()
    proc.err.start()
    try:
        if job is not None:
            job.assign(pi.hProcess)
    except OSError:
        proc.kill()
        proc.close()
        raise
    if w.ResumeThread(pi.hThread) == 0xFFFFFFFF:
        err = win32.last_error()
        proc.kill()
        proc.close()
        raise ctypes.WinError(err, "ResumeThread failed")
    return proc


class RunResult:
    __slots__ = ("rc", "out", "err", "seconds", "timed_out", "first_line_ms", "pid", "error")

    def __init__(self, rc, out, err, seconds, timed_out, first_line_ms, pid, error=None):
        self.rc, self.out, self.err, self.seconds = rc, out, err, seconds
        self.timed_out, self.first_line_ms, self.pid, self.error = timed_out, first_line_ms, pid, error

    def tail(self, n=10):
        text = (self.err or "") + (self.out or "")
        return "\n".join(text.strip().splitlines()[-n:])


def run_contained(argv, *, cwd, env, sid, job, timeout_s, lpac=False,
                  win32k_lockdown=False):  # pragma: no cover - Windows only
    """Spawn, wait at most ``timeout_s`` (then the job is terminated), collect the output. A start
    failure is returned as ``RunResult.error``, never raised."""
    try:
        proc = spawn(argv, cwd=cwd, env=env, sid=sid, lpac=lpac, job=job, win32k_lockdown=win32k_lockdown)
    except OSError as exc:
        return RunResult(None, "", "", 0.0, False, None, None, f"{type(exc).__name__}: {exc}")
    rc = proc.wait(timeout_s)
    timed_out = rc is None
    if timed_out:
        job.terminate(9)
        rc = proc.wait(5.0)
    proc.out.join(5.0)
    proc.err.join(5.0)
    first = proc.out.first_line_at
    result = RunResult(rc, proc.out.text(), proc.err.text(), time.perf_counter() - proc.started, timed_out,
                       None if first is None else round((first - proc.started) * 1000.0, 1), proc.pid)
    proc.close()
    return result
