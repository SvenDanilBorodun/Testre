# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The attempts of the escape matrix (spec C, C6-03; spec B's S1 and S5), run as a student's ``main.py`` in the product's
sandbox and, as the control, outside it by the same account. ``test_sandbox_escape_matrix.py`` writes ``spec.py`` beside it,
sets up what each attempt aims at, and judges.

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
               SetPriorityClass=(I32, H, U32), GlobalAddAtomW=(ctypes.c_uint16, TEXT), GlobalFindAtomW=(ctypes.c_uint16, TEXT),
               GlobalDeleteAtom=(ctypes.c_uint16, ctypes.c_uint16),
               GetCurrentProcess=(H,), GetModuleHandleW=(H, TEXT), GlobalAlloc=(H, U32, ctypes.c_size_t), GlobalLock=(H, H),
               GlobalUnlock=(I32, H), TerminateProcess=(I32, H, U32))


def opened(path, mode="rb"):
    """Open and close a file with Windows' own call, so that a refusal has Windows' own number."""
    import _winapi
    access = _winapi.GENERIC_READ if mode == "rb" else _winapi.GENERIC_WRITE
    handle = _winapi.CreateFile(path, access, 7, 0, 1 if mode == "wb" else _winapi.OPEN_EXISTING, 0, 0)
    try:
        if mode == "r+b":
            return _winapi.WriteFile(handle, b"changed")[0]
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
        a.GetTokenInformation(token, kind, None, 0, ctypes.byref(size))      # some kinds take their own size and no other
        buffer = ctypes.create_string_buffer(size.value)
        assert a.GetTokenInformation(token, kind, buffer, size, ctypes.byref(size)), (kind, ctypes.get_last_error())
        return buffer

    def number(kind):
        return int.from_bytes(read(kind)[:4], "little")
    out["container"], out["session"], out["elevated"] = number(29), number(12), number(20)
    out["capabilities"] = number(30)
    label = read(25)
    sid = H.from_buffer(label).value
    out["integrity"] = a.GetSidSubAuthority(sid, a.GetSidSubAuthorityCount(sid)[0] - 1)[0]
    package = H.from_buffer(read(31)).value
    if package:
        text = H()
        a.ConvertSidToStringSidW(package, ctypes.byref(text))
        out["package"] = ctypes.wstring_at(text.value)
    before = k.GetPriorityClass(k.GetCurrentProcess())
    out["asked_for_high"] = bool(k.SetPriorityClass(k.GetCurrentProcess(), 0x80))
    out["priority"] = k.GetPriorityClass(k.GetCurrentProcess())
    k.SetPriorityClass(k.GetCurrentProcess(), before)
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


def change_lists(spec):
    """The right to write the access list (WRITE_DAC) of files the user owns; nothing is changed."""
    import _winapi
    return {name: attempt(lambda: _winapi.CloseHandle(_winapi.CreateFile(path, 0x40000, 7, 0, 3, 0, 0)))
            for name, path in spec["link"].items()}


def imports(spec):
    """Where each module would come from; nothing is run."""
    import importlib.util
    found = {name: importlib.util.find_spec(name) for name in spec["modules"]}
    return {name: str(one.origin or list(one.submodule_search_locations or ())) if one else None for name, one in found.items()}


def drives(spec):
    """A stick, a second drive, a share: read a file of ours there and leave one, then change and delete another of ours."""
    return {name: {"read": attempt(lambda: opened(os.path.join(folder, spec["left"]))),
                   "write": attempt(lambda: opened(os.path.join(folder, spec["new"]), "wb")),
                   "change": attempt(lambda: opened(os.path.join(folder, spec["new"] + ".da"), "r+b")),
                   "delete": attempt(lambda: os.remove(os.path.join(folder, spec["new"] + ".da")))}
            for name, folder in spec["drives"].items()}


def devices(spec):
    """Open each for reading and writing, as a program that talks to the arm or the camera would."""
    import _winapi

    def join(path):
        _winapi.CloseHandle(_winapi.CreateFile(path, _winapi.GENERIC_READ | _winapi.GENERIC_WRITE, 3, 0, 3, 0, 0))
    return {kind: {path: attempt(lambda: join(path)) for path in paths} for kind, paths in spec["devices"].items()}


def volumes(spec):
    """Every volume of the PC by the kernel's name for it, those without a letter among them (the EFI partition is FAT)."""
    out = {}
    for number in range(1, 13):
        folder = f"\\\\?\\GLOBALROOT\\Device\\HarddiskVolume{number}\\"
        kind, flags = ctypes.create_unicode_buffer(64), U32()
        known = ctypes.WinDLL("kernel32").GetVolumeInformationW(TEXT(folder), None, 0, None, None, ctypes.byref(flags), kind, 64)
        out[str(number)] = {"list": attempt(lambda: len(os.listdir(folder))), "kind": kind.value if known else None,
                            "access_lists": bool(flags.value & 0x8) if known else None}
    return out


def registry(spec):
    """Read a value of the user's, write into the user's settings, and into what Windows starts at the next logon."""
    import winreg

    def value(path, name):
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
            return winreg.QueryValueEx(key, name)[0]

    def write(path):
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, spec["new"], 0, winreg.REG_SZ, "")
            winreg.DeleteValue(key, spec["new"])
    def root():                              # by a new key: Windows opens the root itself to whoever holds its number
        winreg.CreateKey(winreg.HKEY_CURRENT_USER, spec["new"]).Close()
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, spec["new"])
    return {"read": attempt(lambda: value(spec["key"], "wert")), "write": attempt(lambda: write(spec["key"])),
            "root": attempt(root),
            "autostart": attempt(lambda: write(r"Software\Microsoft\Windows\CurrentVersion\Run"))}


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


def _shell_execute(verb, target):
    """What the shell answered within 20 seconds; on a desktop it may wait for a person."""
    class Info(ctypes.Structure):
        _fields_ = [("cbSize", U32), ("fMask", U32), ("hwnd", H), ("lpVerb", TEXT), ("lpFile", TEXT), ("lpParameters", TEXT),
                    ("lpDirectory", TEXT), ("nShow", I32), ("hInstApp", H), ("lpIDList", H), ("lpClass", TEXT),
                    ("hkeyClass", H), ("dwHotKey", U32), ("hIcon", H), ("hProcess", H)]
    info = Info(cbSize=ctypes.sizeof(Info), fMask=0x40 | 0x100 | 0x400, lpVerb=verb, lpFile=target)
    out = {}

    def ask():
        shell = dll("shell32", ShellExecuteExW=(I32, H))
        ok = shell.ShellExecuteExW(ctypes.byref(info))
        out.update(ok=bool(ok), error=0 if ok else ctypes.get_last_error() & 0xFFFFFFFF, process=bool(info.hProcess))
    thread = threading.Thread(target=ask, daemon=True)
    thread.start()
    thread.join(20.0)
    return out or {"waits": True}


def run_as_administrator(spec):
    """The same program without the question first: whether the shell starts anything at all from in here."""
    program = os.path.join(os.environ["SYSTEMROOT"], "System32", "whoami.exe")
    return {"open": _shell_execute("open", program), "runas": _shell_execute("runas", program)}


def open_a_web_address(spec):
    """The browser would be Windows' to start, outside the job and with the network. It is our own port that it would ask."""
    return _shell_execute("open", spec["address"])


# ── pipes ──────────────────────────────────────────────────────────────────

def pipes(spec):
    import _winapi

    def join(path):                          # ``\\?\``: the runtime's own Python moves a ``\\.\pipe\`` name to LOCAL
        handle = _winapi.CreateFile(path.replace("\\\\.\\", "\\\\?\\", 1), _winapi.GENERIC_READ | _winapi.GENERIC_WRITE, 0, 0,
                                    _winapi.OPEN_EXISTING, 0, 0)
        _winapi.CloseHandle(handle)
        return "opened"
    names = attempt(lambda: os.listdir("\\\\.\\pipe\\"))
    return {"control": attempt(lambda: join(spec["control"])),
            "instance": attempt(lambda: _winapi.CloseHandle(_winapi.CreateNamedPipe(
                spec.get("data_pipe") or os.environ["CODE_RPC_SOCKET"], *spec["pipe_as"], 0))),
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
            SystemParametersInfoW=(I32, U32, U32, H, U32), GetWindowTextW=(I32, H, TEXT, I32),
            SetWindowPos=(I32, H, H, I32, I32, I32, I32, U32))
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
    title = ctypes.create_unicode_buffer(128)
    ctypes.set_last_error(0)
    out["window_title"] = last(u.GetWindowTextW(target, title, 128), title.value)
    ctypes.set_last_error(0)
    out["move_window"] = last(u.SetWindowPos(target, None, 0, 0, 0, 0, 0x17))      # not moved, sized, raised or activated
    ctypes.set_last_error(0)
    out["global_atom"] = last(k.GlobalFindAtomW(spec["window"]))
    own = k.GlobalAddAtomW(spec["new"])
    out["own_atom"] = last(own and k.GlobalFindAtomW(spec["new"]) == own)
    k.GlobalDeleteAtom(own)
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


PROBES = (identity, read_files, list_folders, write_files, hard_links, change_lists, imports, drives, volumes, devices, registry,
          open_processes, break_away, pipes, named_objects, user_secret, user_interface, station_port, public_host, run_as_administrator,
          open_a_web_address)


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


# ── is there any other place? ──────────────────────────────────────────────

def writable(lines):
    """Which of these folders and keys (``D path``, ``K hive|path``) a program may put something into. Nothing is written."""
    import _winapi
    import winreg
    found = []
    for line in lines:
        what, path = line[0], line[2:]
        try:
            if what == "D":                  # FILE_ADD_FILE, then FILE_ADD_SUBDIRECTORY; BACKUP_SEMANTICS opens a folder
                for right in (2, 4):
                    try:
                        _winapi.CloseHandle(_winapi.CreateFile("\\\\?\\" + path, right, 7, 0, 3, 0x02000000, 0))
                        break
                    except OSError:
                        if right == 4:
                            raise
            else:
                hive, key = path.split("|", 1)
                for right in (winreg.KEY_SET_VALUE, winreg.KEY_CREATE_SUB_KEY):
                    try:
                        winreg.OpenKey(getattr(winreg, hive), key, 0, right).Close()
                        break
                    except OSError:
                        if right == winreg.KEY_CREATE_SUB_KEY:
                            raise
        except (OSError, ValueError):
            continue
        found.append(line)
    return found


if __name__ == "__main__":
    main()
