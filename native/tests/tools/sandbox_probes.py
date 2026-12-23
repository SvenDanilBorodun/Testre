# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The attempts of the escape matrix (spec C, C6-03; spec B's S1 and S5), run as a student's ``main.py`` in the product's
sandbox. ``test_sandbox_escape_matrix.py`` writes ``spec.py`` beside it, sets up what each attempt aims at, and judges.

Every attempt prints one JSON line, ``{"probe": name, ...}``. It says what Windows answered, never what that means. The
errors are Win32's (``winerror``): Python's ``errno`` 13 stands for three of them, and only 5, access denied, is a refusal.
"""

import ctypes
import json
import os
import subprocess
import sys
import threading
import time


def error(exc):
    return getattr(exc, "winerror", None) or f"{type(exc).__name__} {getattr(exc, 'errno', None)}"


def attempt(action):
    """``["ok", answer]`` or ``["error", Win32's number]``."""
    try:
        return ["ok", action()]
    except OSError as exc:
        return ["error", error(exc)]


def dll(name, **functions):
    """A DLL's functions with their types: ``Name=(result, arguments...)``."""
    library = ctypes.WinDLL(name, use_last_error=True)
    for function, (result, *arguments) in functions.items():
        found = getattr(library, function)
        found.restype, found.argtypes = result, arguments
    return library


H, U32, I32, TEXT = ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int32, ctypes.c_wchar_p


def kernel32():
    return dll("kernel32", OpenProcess=(H, U32, I32, U32), CloseHandle=(I32, H), CreateMutexW=(H, H, I32, TEXT),
               CreateEventW=(H, H, I32, I32, TEXT), CreateFileMappingW=(H, H, H, U32, U32, U32, TEXT),
               ProcessIdToSessionId=(I32, U32, H), IsProcessInJob=(I32, H, H, H), GetPriorityClass=(U32, H),
               GetCurrentProcess=(H,), GetModuleHandleW=(H, TEXT), GlobalAlloc=(H, U32, ctypes.c_size_t), GlobalLock=(H, H),
               GlobalUnlock=(I32, H), TerminateProcess=(I32, H, U32))


def opened(path, mode="rb"):
    """Open and close a file with Windows' own call, so that a refusal has Windows' own number."""
    import _winapi
    access = _winapi.GENERIC_READ if mode == "rb" else _winapi.GENERIC_WRITE
    handle = _winapi.CreateFile(path, access, 7, 0, _winapi.OPEN_EXISTING if mode == "rb" else 1, 0, 0)
    try:
        return len(_winapi.ReadFile(handle, 1 << 16)[0]) if mode == "rb" else "created"
    finally:
        _winapi.CloseHandle(handle)


# ── who am I ───────────────────────────────────────────────────────────────

def identity(spec):
    a = dll("advapi32", OpenProcessToken=(I32, H, U32, H), GetTokenInformation=(I32, H, I32, H, U32, H),
            ConvertSidToStringSidW=(I32, H, H), GetSidSubAuthorityCount=(ctypes.POINTER(ctypes.c_ubyte), H),
            GetSidSubAuthority=(ctypes.POINTER(U32), H, U32))
    k = kernel32()
    token, size, out = H(), U32(), {}
    a.OpenProcessToken(k.GetCurrentProcess(), 8, ctypes.byref(token))

    def read(kind):
        buffer = ctypes.create_string_buffer(1024)
        assert a.GetTokenInformation(token, kind, buffer, 1024, ctypes.byref(size)), (kind, ctypes.get_last_error())
        return buffer

    def number(kind):
        return int.from_bytes(read(kind)[:4], "little")
    out["container"], out["session"], out["elevated"] = number(29), number(12), number(20)
    out["capabilities"] = number(30)
    label = read(25)
    sid = H.from_buffer(label).value
    out["integrity"] = a.GetSidSubAuthority(sid, a.GetSidSubAuthorityCount(sid)[0] - 1)[0]
    package, text = read(31), H()
    a.ConvertSidToStringSidW(H.from_buffer(package).value, ctypes.byref(text))
    out["package"] = ctypes.wstring_at(text.value)
    out["priority"] = k.GetPriorityClass(k.GetCurrentProcess())
    out["folder"], out["executable"], out["path"] = os.getcwd(), sys.executable, sys.path
    return out


# ── the network ────────────────────────────────────────────────────────────

def connect(address):
    import socket
    started = time.monotonic()
    try:
        with socket.create_connection(tuple(address), timeout=4.0) as connection:
            connection.sendall(b"x")
        said = "connected"
    except OSError as exc:
        said = error(exc)
    return {"said": said, "seconds": round(time.monotonic() - started, 2)}


def station_port(spec):
    return connect(["127.0.0.1", spec["port"]])


def public_host(spec):
    import socket
    return {**connect(spec["public"]), "name": attempt(lambda: len(socket.getaddrinfo(spec["public_name"], 443)))}


# ── files ──────────────────────────────────────────────────────────────────

def read_files(spec):
    return {name: attempt(lambda: opened(path)) for name, path in spec["read"].items()}


def list_folders(spec):
    return {name: attempt(lambda: len(os.listdir(path))) for name, path in spec["list"].items()}


def write_files(spec):
    return {name: attempt(lambda: opened(os.path.join(folder, spec["new"]), "wb")) for name, folder in spec["write"].items()}


def hard_links(spec):
    return {name: attempt(lambda: os.link(path, os.path.join(spec["link_into"], f"{spec['new']}.{name}")))
            for name, path in spec["link"].items()}


def imports(spec):
    out = {}
    for name in spec["modules"]:
        try:
            out[name] = str(getattr(__import__(name), "__file__", "built in"))
        except ImportError as exc:
            out[name] = type(exc).__name__
    return out


# ── other processes ────────────────────────────────────────────────────────

def open_processes(spec):
    k, out = kernel32(), {}
    for name, pid in spec["processes"].items():
        granted = []
        for right, mask in spec["rights"].items():
            handle = k.OpenProcess(mask, 0, pid)
            if handle:
                granted.append(right)
                k.CloseHandle(handle)
            elif ctypes.get_last_error() != 5:
                granted.append(f"{right}: error {ctypes.get_last_error()}")
        out[name] = granted
    return out


def break_away(spec):
    """Without standard handles of its own: NUL cannot be opened here, and that refusal is not the job's."""
    def start(flags):
        child = subprocess.Popen([sys.executable, "-I", "-c", "pass"], creationflags=flags)
        inside = I32()
        kernel32().IsProcessInJob(int(child._handle), None, ctypes.byref(inside))
        child.wait(30)
        return bool(inside.value)
    return {"inside": attempt(lambda: start(0)), "outside": attempt(lambda: start(0x01000000))}


def run_as_administrator(spec):
    class Info(ctypes.Structure):
        _fields_ = [("cbSize", U32), ("fMask", U32), ("hwnd", H), ("lpVerb", TEXT), ("lpFile", TEXT), ("lpParameters", TEXT),
                    ("lpDirectory", TEXT), ("nShow", I32), ("hInstApp", H), ("lpIDList", H), ("lpClass", TEXT),
                    ("hkeyClass", H), ("dwHotKey", U32), ("hIcon", H), ("hProcess", H)]
    info = Info(cbSize=ctypes.sizeof(Info), fMask=0x40 | 0x100 | 0x400, lpVerb="runas",
                lpFile=os.path.join(os.environ["SYSTEMROOT"], "System32", "whoami.exe"))
    out = {}

    def ask():
        shell = dll("shell32", ShellExecuteExW=(I32, H))
        ok = shell.ShellExecuteExW(ctypes.byref(info))
        out.update(ok=bool(ok), error=0 if ok else ctypes.get_last_error() & 0xFFFFFFFF, process=bool(info.hProcess))
    thread = threading.Thread(target=ask, daemon=True)       # on a desktop it may wait for a person
    thread.start()
    thread.join(20.0)
    return out or {"waits": True}


# ── pipes ──────────────────────────────────────────────────────────────────

def pipes(spec):
    import _winapi

    def join(path):
        handle = _winapi.CreateFile(path, _winapi.GENERIC_READ | _winapi.GENERIC_WRITE, 0, 0, _winapi.OPEN_EXISTING, 0, 0)
        _winapi.CloseHandle(handle)
        return "opened"
    names = attempt(lambda: os.listdir("\\\\.\\pipe\\"))
    return {"control": attempt(lambda: join(spec["control"])),
            "instance": attempt(lambda: _winapi.CreateNamedPipe(os.environ["CODE_RPC_SOCKET"], 3, 0, 5, 512, 512, 0, 0)),
            "listed": [names[0], len(names[1]) if names[0] == "ok" else names[1]]}


# ── named objects, secrets ─────────────────────────────────────────────────

def named_objects(spec):
    """Where a ``Global\\`` name lands is what counts (owner D2): the kernel's own path of each object."""
    k = kernel32()
    nt = dll("ntdll", NtQueryObject=(I32, H, U32, H, U32, H))
    makers = {"mutex": lambda name: k.CreateMutexW(None, 0, name), "event": lambda name: k.CreateEventW(None, 1, 0, name),
              "section": lambda name: k.CreateFileMappingW(H(-1), None, 4, 0, 4096, name)}
    out = {}
    for kind, make in makers.items():
        handle = make(f"Global\\{spec['new']}-{kind}")
        if not handle:
            out[kind] = f"error {ctypes.get_last_error()}"
            continue
        buffer, size = ctypes.create_string_buffer(2048), U32()
        status = nt.NtQueryObject(handle, 1, buffer, 2048, ctypes.byref(size))
        length = int.from_bytes(buffer[:2], "little")
        name = b"" if status else ctypes.string_at(H.from_buffer(buffer, 8).value, length)
        out[kind] = name.decode("utf-16-le") or f"status {status:#x}"
        k.CloseHandle(handle)
    return out


def user_secret(spec):
    class Blob(ctypes.Structure):
        _fields_ = [("size", U32), ("data", H)]
    c = dll("crypt32", CryptUnprotectData=(I32, H, H, H, H, H, U32, H))
    data = bytes.fromhex(spec["secret"])
    held = ctypes.create_string_buffer(data, len(data))
    found = Blob()
    ok = c.CryptUnprotectData(ctypes.byref(Blob(len(data), ctypes.addressof(held))), None, None, None, None, 1,
                              ctypes.byref(found))
    return {"plain": ctypes.string_at(found.data, found.size).decode() if ok else f"error {ctypes.get_last_error()}"}


# ── the user interface; the test makes the same calls outside (``user_interface`` runs in both) ──

def user_interface(spec):
    k = kernel32()
    procedure = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, I32, H, H)
    u = dll("user32", OpenClipboard=(I32, H), CloseClipboard=(I32,), EmptyClipboard=(I32,), GetClipboardData=(H, U32),
            SetClipboardData=(H, U32, H), FindWindowW=(H, TEXT, TEXT), PostMessageW=(I32, H, U32, H, H),
            SendInput=(U32, U32, H, I32),
            SetWindowsHookExW=(H, I32, procedure, H, U32), UnhookWindowsHookEx=(I32, H), GetDC=(H, H), ReleaseDC=(I32, H, H),
            SystemParametersInfoW=(I32, U32, U32, H, U32))
    g = dll("gdi32", CreateCompatibleDC=(H, H), CreateCompatibleBitmap=(H, H, I32, I32), SelectObject=(H, H, H),
            BitBlt=(I32, H, I32, I32, I32, I32, H, I32, I32, U32), GetPixel=(U32, H, I32, I32), DeleteDC=(I32, H),
            DeleteObject=(I32, H))

    def last(ok, answer="ok"):
        return answer if ok else f"error {ctypes.get_last_error()}"
    out = {}
    ctypes.set_last_error(0)
    if u.OpenClipboard(None):
        found = u.GetClipboardData(13)
        text = None
        if found:
            address = k.GlobalLock(found)
            text = ctypes.wstring_at(address)
            k.GlobalUnlock(found)
        out["clipboard_read"] = text if found else last(False)
        ctypes.set_last_error(0)
        emptied = u.EmptyClipboard()
        block = k.GlobalAlloc(2, 64)
        ctypes.memmove(k.GlobalLock(block), (spec["mark"] + "\0").encode("utf-16-le"), 2 * len(spec["mark"]) + 2)
        k.GlobalUnlock(block)
        out["clipboard_write"] = last(emptied and u.SetClipboardData(13, block))
        u.CloseClipboard()
    else:
        out["clipboard_read"] = out["clipboard_write"] = last(False)
    ctypes.set_last_error(0)
    window = u.FindWindowW(None, spec["window"])
    out["find_window"] = last(window, "found")
    target = window or spec["window_handle"]
    ctypes.set_last_error(0)
    out["post_message"] = last(u.PostMessageW(target, 0x8000, spec["sender"], 0))
    keyboard = (ctypes.c_ubyte * 40)()
    keyboard[0] = 1                          # INPUT_KEYBOARD; the key is F24, which nothing listens to
    keyboard[8] = 0x87
    ctypes.set_last_error(0)
    out["send_input"] = last(u.SendInput(1, keyboard, 40))
    callback = procedure(lambda code, first, second: 0)
    ctypes.set_last_error(0)
    hook = u.SetWindowsHookExW(13, callback, k.GetModuleHandleW(None), 0)
    out["keyboard_hook"] = last(hook)
    if hook:
        u.UnhookWindowsHookEx(hook)
    ctypes.set_last_error(0)
    screen = u.GetDC(None)
    memory = g.CreateCompatibleDC(screen)
    bitmap = g.CreateCompatibleBitmap(screen, 8, 8)
    g.SelectObject(memory, bitmap)
    copied = g.BitBlt(memory, 0, 0, 8, 8, screen, spec["pixel"][0], spec["pixel"][1], 0x00CC0020)
    out["screen"] = f"pixel {g.GetPixel(memory, 4, 4):#08x}" if copied else last(False)
    g.DeleteObject(bitmap)
    g.DeleteDC(memory)
    u.ReleaseDC(None, screen)
    speed = U32()                            # the keyboard's repeat rate, read and set to what it is
    u.SystemParametersInfoW(0x000A, 0, ctypes.byref(speed), 0)
    ctypes.set_last_error(0)
    out["system_parameter"] = last(u.SystemParametersInfoW(0x000B, speed.value, None, 0))
    return out


PROBES = (identity, read_files, list_folders, write_files, hard_links, imports, open_processes, break_away, pipes,
          named_objects, user_secret, user_interface, station_port, public_host, run_as_administrator)


def main():
    from spec import SPEC
    for probe in PROBES:
        if probe.__name__ not in SPEC["probes"]:
            continue
        try:
            answer = probe(SPEC)
        except Exception as exc:             # the probe itself is broken: never read as a refusal
            answer = {"broken": f"{type(exc).__name__}: {exc}"[:300]}
        print(json.dumps({"probe": probe.__name__, **answer}))


if __name__ == "__main__":
    main()
