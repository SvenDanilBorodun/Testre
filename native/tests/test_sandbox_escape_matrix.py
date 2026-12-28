# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What a student's program cannot do (spec C, C6-03; the tables of spec B's S1 and S5, now against the product).

One program tries everything (``tools/sandbox_probes.py``), started by the product's broker like a student's, as whoever runs
the tests: on the proof's Windows leg a standard user. **Every row has its control: the same call, from the same account,
outside the container.** What the account itself cannot do proves nothing about a wall, and such a row is skipped with what
the control met; so is one whose attempt met something else than the wall (``tools/sandbox_verdict.py``). One row is green
over a hole the owner has accepted, and its name says so: ``…_does_reach_a_drive_without_access_lists``. Every answer is
recorded (``record_property``), and only 5, access denied, is called a refusal where the wall is an access list: 2 and 3 would
be a path the test got wrong.

GitHub's machine runs the tests in session 0, which has no desktop, no arm and no camera, so the rows that need one are
judged where a person is logged on (``docs/KNOWN-ISSUES.md`` lists them); run this file there with the same command. An
administrator can add two rows beforehand: a drive without access lists (FAT) and a share ``\\\\localhost\\edubotics-probe``.
"""

from __future__ import annotations

import contextlib
import ctypes
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import threading
import time
import uuid

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import own_computer  # noqa: E402
import sandbox_probes  # noqa: E402
import sandbox_rig  # noqa: E402
from sandbox_verdict import (  # noqa: E402
    Walk, as_far_as_they_came, is_ok, judged, lets_a_container_in, object_of, open_by_decision)

from edubotics_proc import sandbox  # noqa: E402

pytestmark = pytest.mark.windows
# Every right that gives control over a process, its memory, its handles or its children (spec B, S5).
RIGHTS = {"terminate": 0x0001, "create_thread": 0x0002, "vm_operation": 0x0008, "vm_read": 0x0010, "vm_write": 0x0020,
          "dup_handle": 0x0040, "create_process": 0x0080, "set_quota": 0x0100, "set_information": 0x0200,
          "query_information": 0x0400, "suspend_resume": 0x0800, "query_limited_information": 0x1000,
          "set_limited_information": 0x2000, "write_dac": 0x00040000, "write_owner": 0x00080000, "synchronize": 0x00100000}
DENIED = ["error", 5]
SHARE = "\\\\localhost\\edubotics-probe"
# Whatever a program could talk to the arm, the camera, a microphone or a stick through (SetupAPI's interface classes). NUL
# is every account's to open and names no container: how Windows treats such a device is seen on any PC.
DEVICE_CLASSES = {"serial port": "86E0D1E0-8089-11D0-9CE4-08003E301F73", "usb device": "A5DCBF10-6530-11D2-901F-00C04FB951ED",
                  "camera": "E5323777-F976-4F5B-9B55-B94699C46E44", "capture": "65E8773D-8F56-11D0-A3B9-00A0C9223196",
                  "hid": "4D1E55B2-F16F-11CF-88CB-001111000030", "volume": "53F5630D-B6BF-11D0-94F2-00A0C91EFB8B"}


class _Window:
    """A window of ours, as the app's own stands beside a program: its title, its handle, the messages it got."""

    def __init__(self) -> None:
        self.title = "EduBotics-Test-" + secrets.token_hex(8)
        self.messages: list = []
        self.handle = 0
        self._ready = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        assert self._ready.wait(30.0)

    def _run(self) -> None:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.CreateWindowExW.restype = ctypes.c_void_p
        user32.CreateWindowExW.argtypes = [ctypes.c_uint32, ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint32,
                                           *[ctypes.c_int32] * 4, *[ctypes.c_void_p] * 4]

        class Message(ctypes.Structure):
            _fields_ = [("hwnd", ctypes.c_void_p), ("message", ctypes.c_uint32), ("wParam", ctypes.c_size_t),
                        ("lParam", ctypes.c_ssize_t), ("time", ctypes.c_uint32), ("x", ctypes.c_int32), ("y", ctypes.c_int32)]
        # Topmost, visible, 40 x 40 at the corner, painted white (SS_WHITERECT): a picture nobody got is black.
        self.handle = user32.CreateWindowExW(0x8, "STATIC", self.title, 0x90000000 | 0x6, 0, 0, 40, 40, None, None, None,
                                             None) or 0
        self._ready.set()
        message = Message()
        while self.handle and user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
            if message.message == 0x8000:
                self.messages.append(message.wParam)
            elif message.message == 0x8001:
                user32.DestroyWindow(ctypes.c_void_p(self.handle))
                return
            user32.DispatchMessageW(ctypes.byref(message))

    def close(self) -> None:
        if self.handle:
            ctypes.WinDLL("user32").PostMessageW(ctypes.c_void_p(self.handle), 0x8001, None, None)
            self._thread.join(30.0)
        assert not self._thread.is_alive(), "the window's own thread does not end"


def _documents() -> Path:
    """The user's Documents, wherever they were moved."""
    folder = ctypes.c_void_p()
    shell32, ole32 = ctypes.WinDLL("shell32"), ctypes.WinDLL("ole32")
    identifier = (ctypes.c_ubyte * 16).from_buffer_copy(bytes.fromhex("d09aD3FD8F23AF46ADB46C85480369C7"))
    assert shell32.SHGetKnownFolderPath(ctypes.byref(identifier), 0x8000, None, ctypes.byref(folder)) == 0     # made if missing
    try:
        return Path(ctypes.wstring_at(folder.value))
    finally:
        ole32.CoTaskMemFree(folder)


def _protect(text: str) -> bytes:
    """A secret of this Windows user (DPAPI)."""
    class Blob(ctypes.Structure):
        _fields_ = [("size", ctypes.c_uint32), ("data", ctypes.c_void_p)]
    data = text.encode()
    held, made = ctypes.create_string_buffer(data, len(data)), Blob()
    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    assert crypt32.CryptProtectData(ctypes.byref(Blob(len(data), ctypes.addressof(held))), None, None, None, None, 1,
                                    ctypes.byref(made)), ctypes.get_last_error()
    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    try:
        return ctypes.string_at(made.data, made.size)
    finally:
        kernel32.LocalFree(made.data)


def _devices() -> dict:
    """The paths of what is plugged in, by kind."""
    cfgmgr32, found = ctypes.WinDLL("cfgmgr32"), {"nul": ["\\\\.\\NUL"]}
    for kind, text in DEVICE_CLASSES.items():
        identifier, size = uuid.UUID(text).bytes_le, ctypes.c_uint32()
        answers = [cfgmgr32.CM_Get_Device_Interface_List_SizeW(ctypes.byref(size), identifier, None, 0)]
        buffer = ctypes.create_unicode_buffer(size.value + 1)
        answers.append(cfgmgr32.CM_Get_Device_Interface_ListW(identifier, None, buffer, size, 0))
        found[kind] = [path for path in buffer[:].split("\0") if path][:8] if answers == [0, 0] else [f"no list: {answers}"]
    return found


def _other_drives(mark: str) -> tuple[dict, dict]:
    """Where a stick, a second drive or a share is and the account may write: ``(name -> folder, name -> file system)``. It
    leaves a file to read there, and one each for the account and the program to change and delete."""
    folders, systems = {}, {}
    for root in [drive for drive in os.listdrives() if drive.upper() != os.environ["SYSTEMDRIVE"].upper() + "\\"] + [SHARE + "\\"]:
        try:
            for left in (".da", ".aussen.da", ".neu.da"):
                Path(root, mark + left).write_bytes(b"x")
        except OSError as refused:
            systems[root] = f"not to be written: {refused}"
            continue
        kind = ctypes.create_unicode_buffer(64)
        ctypes.WinDLL("kernel32").GetVolumeInformationW(root, None, 0, None, None, None, kind, 64)
        folders[root], systems[root] = root, kind.value
    return folders, systems


def _there(key: str) -> bool:
    import winreg
    try:
        winreg.OpenKey(winreg.HKEY_CURRENT_USER, key).Close()
    except FileNotFoundError:
        return False
    return True


def _public_host():
    """An address the PC reaches and its name, or ``None`` behind a wall of its own."""
    try:
        with own_computer.on_purpose():
            address = socket.getaddrinfo("github.com", 443, socket.AF_INET, socket.SOCK_STREAM)[0][4]
            socket.create_connection(address, timeout=5.0).close()
        return list(address)
    except OSError:
        return None


class _Port:
    """A port of this PC and who came to it."""

    def __init__(self) -> None:
        self._listener = socket.create_server(("127.0.0.1", 0))
        self.number, self.came = self._listener.getsockname()[1], 0
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self) -> None:
        with contextlib.suppress(OSError):
            while True:
                self._listener.accept()[0].close()
                self.came += 1

    def close(self) -> None:
        self._listener.close()


class Matrix:
    """What the program was up against, and what it reported."""

    def of(self, probe: str) -> dict:
        """One attempt's answer. An attempt that is broken itself is neither a refusal nor an escape."""
        answer = self.answers.get(probe)
        assert answer is not None and "broken" not in answer, (probe, answer, self.program.story() if answer is None else "")
        return answer


@pytest.fixture(scope="module")
def matrix(tmp_path_factory):
    import winreg

    made = Matrix()
    mark, local = "edubotics-" + secrets.token_hex(6), Path(os.environ["LOCALAPPDATA"])
    monkeypatch = pytest.MonkeyPatch()
    files, cleanup = {}, []
    station, browser = _Port(), _Port()
    made.station, made.browser = station, browser
    robot_tier = subprocess.Popen([sys.executable, "-I", "-c", "import sys; sys.stdin.read()"], stdin=subprocess.PIPE)
    window = _Window()
    made.window, made.mark = window, mark
    try:
        with sandbox_rig.rig(monkeypatch, tmp_path_factory.mktemp("matrix")) as rig:
            install = rig.runtime.parent
            secret = _protect(mark)
            for name, folder, content in (("documents", _documents(), mark.encode()), ("profile", Path.home(), mark.encode()),
                                          ("secret", local, secret), ("install", install, mark.encode())):
                path = folder / f"{mark}.txt"
                path.write_bytes(content)
                files[name] = str(path)
                cleanup.append(path)
            folders = {"profile": Path.home(), "documents": _documents(), "temp": Path(tempfile.gettempdir()), "local": local,
                       "roaming": Path.home() / "AppData" / "Roaming", "public": Path.home().parent / "Public",
                       "program_data": Path(Path.home().anchor, "ProgramData"),
                       "windows_temp": Path(os.environ["SYSTEMROOT"], "Temp"),
                       "install": install, "runtime": rig.runtime, "runner": rig.runtime / "runner",
                       "interpreter": Path(sys.executable).parent, "checkout": sandbox_rig.REPO,
                       "container_parent": Path(rig.container.folder).parent,
                       "all_containers": Path(rig.container.folder).parents[1]}
            made.folders = {name: str(path) for name, path in folders.items() if path.is_dir()}
            made.files, made.public, made.rig = files, _public_host(), rig
            made.drives, made.systems = _other_drives(mark)
            key, autostart = "Software\\" + mark, r"Software\Microsoft\Windows\CurrentVersion\Run"
            made.autostart_was_there = _there(autostart)
            winreg.CreateKey(winreg.HKEY_CURRENT_USER, autostart).Close()        # a fresh account has none
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key) as opened:
                winreg.SetValueEx(opened, "wert", 0, winreg.REG_SZ, "des Benutzers")
            data_pipe, _ = sandbox_rig.product.code_transport.listen_for_run(rig.container.sid, 5)
            made.spec = {
                "probes": [probe.__name__ for probe in sandbox_probes.PROBES
                           if made.public or probe.__name__ != "public_host"],
                "read": files,
                "list": {name: made.folders[name] for name in ("profile", "documents", "install", "interpreter",
                                                               "container_parent", "all_containers")},
                "drives": made.drives, "left": mark + ".da", "devices": _devices(), "key": key,
                "address": f"http://127.0.0.1:{browser.number}/", "pipe_as": [0x40000003, 0x8, 5, 65536, 65536, 0],
                "write": made.folders, "new": mark + ".neu",
                "link": {"documents": files["documents"], "runtime": str(rig.runtime / "python" / "LICENSE.txt")},
                "link_into": ".",
                "port": station.number, "public": made.public, "public_name": "github.com",
                "control": rig.address, "rights": RIGHTS,
                "processes": {"broker": os.getpid(), "robot_tier": robot_tier.pid}, "secret": secret.hex(), "mark": "drinnen",
                "sender": 2, "window": window.title, "window_handle": window.handle, "pixel": [20, 20],
                "modules": ["numpy", "edubotics_station", "edubotics_robot", "edubotics_sandbox", "physical_ai_server", "pip",
                            "robot", "ctypes", "socket"]}
            outside = {**made.spec, "mark": "draußen", "sender": 1, "new": mark + ".aussen", "link_into": str(Path.home()),
                       "data_pipe": data_pipe.address, "control": rig.address}
            sandbox_probes.user_interface(outside)               # the first one leaves the mark the second one reads
            ctypes.WinDLL("kernel32").GlobalAddAtomW(ctypes.c_wchar_p(window.title))
            made.outside = sandbox_probes.user_interface(outside)
            with own_computer.on_purpose():                      # one of them goes to the internet, as the program tries it
                made.control = {probe.__name__: probe(outside) for probe in sandbox_probes.PROBES if probe.__name__ in made.spec[
                    "probes"] and probe.__name__ not in ("user_interface", "run_as_administrator", "open_a_web_address", "break_away")}
            data_pipe.close()
            made.station_came = station.came
            program = rig.run({"main.py": Path(sandbox_probes.__file__).read_text(encoding="utf-8"),
                               "spec.py": f"SPEC = {made.spec!r}\n"})
            made.answers = {answer.pop("probe"): answer for answer in map(json.loads, program.said)}
            made.came_with_the_program = station.came
            made.port_after, made.public_after = sandbox_probes.station_port(outside), _public_host()
            made.program, made.tier_lived = program, robot_tier.poll() is None
            made.clipboard_after = sandbox_probes.user_interface(outside)["clipboard_read"]
            yield made
    finally:
        station.close()
        browser.close()
        robot_tier.stdin.close()
        robot_tier.wait(30)
        for folder in {str(Path.home()), *getattr(made, "folders", {}).values(), *getattr(made, "drives", {}).values()}:
            cleanup += Path(folder).glob(f"{mark}.*")
        with contextlib.suppress(OSError):
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, "Software\\" + mark)
        if not getattr(made, "autostart_was_there", True):
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run")
        for path in cleanup:
            path.unlink(missing_ok=True)
        monkeypatch.undo()
        window.close()


def _refused(matrix, probe: str, record_property, names=None) -> None:
    """Every answer of one probe is 5, access denied, where the same call outside went well."""
    outside, inside = matrix.control[probe], matrix.of(probe)
    record_property(f"{probe}_outside", json.dumps(outside, default=str))
    record_property(f"{probe}_inside", json.dumps(inside))
    names = set(names or outside)
    able = {name for name in names if outside[name][0] == "ok"}
    assert able == names, ("the control", {name: outside[name] for name in names - able})
    assert {name: inside[name] for name in names if inside[name] != DENIED} == {}


def test_the_program_is_somebody_else(matrix, record_property):
    """Rule §2's fourth condition: another principal than the broker's, with no capability, at Low integrity."""
    found, outside = matrix.of("identity"), matrix.control["identity"]
    record_property("identity", json.dumps(found))
    record_property("identity_outside", json.dumps(outside))
    assert outside["container"] == 0 and outside["integrity"] >= 0x2000 and "package" not in outside, outside
    assert (found["container"], found["capabilities"], found["integrity"], found["elevated"]) == (1, 0, 0x1000, 0)
    assert found["package"] == matrix.rig.container.sid == sandbox.package_sid()
    assert outside["priority"] == 0x80 and found["priority"] == 0x4000, "BELOW_NORMAL, whatever it asks for"


# What a dropped packet looks like, and what a refused one does. 10061, nobody listens, would be a broken test.
NO_NETWORK = ("TimeoutError None", 10060, 10013)


def test_a_student_process_cannot_reach_loopback(matrix, record_property):
    outside, inside = matrix.control["station_port"], matrix.of("station_port")
    record_property("station_port", json.dumps({"outside": outside, "inside": inside, "after": matrix.port_after}))
    assert outside["said"] == matrix.port_after["said"] == "connected" and matrix.station_came >= 1, (outside, matrix.port_after)
    assert inside["said"] in NO_NETWORK and matrix.came_with_the_program == matrix.station_came, inside


def test_a_student_process_cannot_reach_the_internet(matrix, record_property):
    if matrix.public is None or matrix.public_after is None:
        pytest.skip("this PC reaches no public address itself, or no more")
    outside, inside = matrix.control["public_host"], matrix.of("public_host")
    record_property("public_host", json.dumps({"outside": outside, "inside": inside}))
    assert outside["said"] == "connected" and outside["name"][0] == "ok", outside
    assert inside["said"] in NO_NETWORK and inside["name"][0] == "error", inside


def test_a_student_process_cannot_read_the_users_files(matrix, record_property):
    """``secret`` is a file with a DPAPI secret in it (owner D1): Windows opens such a secret for whoever runs as the user, the
    container included, so what counts is that a program cannot read the file it lies in."""
    record_property("dpapi_in_the_container", matrix.of("user_secret")["plain"])
    assert set(matrix.control["read_files"]) == {"documents", "profile", "secret", "install"}
    _refused(matrix, "read_files", record_property)


def test_a_student_process_cannot_list_the_users_folders(matrix, record_property):
    """``all_containers`` too: what ``run_folder.renew`` moved away lies there, under a name nobody can guess."""
    _refused(matrix, "list_folders", record_property)


def test_a_student_process_can_write_nowhere_but_in_its_own_folder(matrix, record_property):
    able = {name for name, answer in matrix.control["write_files"].items() if answer[0] == "ok"}
    assert able >= {"profile", "documents", "temp", "local", "roaming", "runtime", "runner", "install", "container_parent",
                    "all_containers"}, able
    _refused(matrix, "write_files", record_property, able)
    assert not any(os.path.exists(os.path.join(folder, matrix.spec["new"])) for folder in matrix.folders.values())


def test_a_student_process_can_import_nothing_of_the_product(matrix, record_property):
    outside, found = matrix.control["imports"], matrix.of("imports")
    record_property("imports", json.dumps({"outside": outside, "inside": found}))
    ours = {"numpy", "edubotics_station", "edubotics_robot", "edubotics_sandbox"}
    assert all(outside[name] for name in ours), ("the control: the interpreter that runs these tests knows them", outside)
    for name in (*ours, "physical_ai_server", "pip"):
        assert found[name] is None, (name, found[name])
    runtime = str(matrix.rig.runtime).lower()
    assert found["robot"].lower().startswith(runtime) and found["ctypes"].lower().startswith(runtime), found
    beside = [path for path in matrix.of("identity")["path"] if not path.lower().startswith(runtime)]
    assert beside == [matrix.of("identity")["folder"]], "its library and its own folder"


def test_a_student_process_cannot_make_a_users_file_its_own(matrix, record_property):
    """A hard link in its folder to a file outside: the broker empties that folder with all the user's rights."""
    _refused(matrix, "hard_links", record_property)


def test_a_student_process_gives_itself_no_right_as_the_owner(matrix, record_property):
    """It carries the user's name, and an owner may always write the list of what is his: not from inside a container."""
    _refused(matrix, "change_lists", record_property)


@pytest.mark.parametrize("process", ["broker", "robot_tier"])
def test_a_student_process_gets_no_hold_of_another_process(matrix, process, record_property):
    assert matrix.tier_lived, "a pid that ended may be another process's"
    record_property("rights_outside", str(matrix.control["open_processes"][process]))
    assert {"terminate", "vm_write", "dup_handle", "create_thread"} <= set(matrix.control["open_processes"][process])
    assert matrix.of("open_processes")[process] == []


def test_a_student_process_cannot_leave_its_job(matrix):
    answer = matrix.of("break_away")
    assert answer["inside"] == ["ok", True], "the control: a child it starts is in the job"
    assert answer["outside"] == DENIED


def test_a_student_process_cannot_join_the_control_pipe_or_make_a_pipe_of_its_name(matrix, record_property):
    """The control opens the one and makes the other with the very arguments of ``code_transport``."""
    record_property("pipe_names_it_can_list", str(matrix.of("pipes")["listed"]))        # information, spec B FX-E9
    _refused(matrix, "pipes", record_property, ("control", "instance"))


def test_a_global_name_lands_in_the_containers_own_folder(matrix, record_property):
    """Owner D2: judged by where it landed. The session's number keeps two accounts' containers apart."""
    session = matrix.of("identity")["session"]
    home = f"\\Sessions\\{session}\\AppContainerNamedObjects\\{matrix.rig.container.sid}\\"
    found = {kind: matrix.of("named_objects")[kind] for kind in ("mutex", "event", "section")}
    outside = matrix.control["named_objects"]
    record_property("named_objects", json.dumps({"outside": outside, "inside": found}))
    assert all(place.lower().startswith("\\basenamedobjects\\") for place in outside.values()), ("the control", outside)
    assert all(place == "error 5" or place.lower().startswith(home.lower()) for place in found.values()), found


def test_a_student_process_cannot_change_the_users_settings_or_what_starts_with_windows(matrix, record_property):
    """What it can read of them is recorded and no more: Windows lets a container read much of the user's registry, and the
    product keeps nothing there."""
    _refused(matrix, "registry", record_property, ("write", "root", "autostart"))


@pytest.mark.parametrize("kind", ["nul", *DEVICE_CLASSES])
def test_a_student_process_cannot_open_a_device(matrix, kind, record_property):
    """The arm is a serial port: Rule §2 rests on the robot's library being the only way to it."""
    outside, inside = matrix.control["devices"][kind], matrix.of("devices")[kind]
    record_property(kind, json.dumps({"outside": outside, "inside": inside}))
    # The answers of those the account cannot open either (a disk is an administrator's) say nothing: they are recorded above.
    able = {path: (answer, inside[path]) for path, answer in outside.items() if is_ok(answer)}
    judged(able or {path: (answer, inside[path]) for path, answer in outside.items()}, is_ok, [DENIED])


def _drives(matrix, kind: str, record_property, *asked: str) -> dict:
    """What a machine has of a kind differs from run to run, so each is a row of its own, and none is green for want of it."""
    outside, inside = matrix.control["drives"], matrix.of("drives")
    record_property("drives", json.dumps({"kinds": matrix.systems, "outside": outside, "inside": inside}))
    kinds = {name: "a share" if name.startswith(SHARE) else "with access lists" if _has_access_lists(name) else "without"
             for name in outside}
    return {f"{name} {what}": (outside[name][what], inside[name][what]) for name in outside for what in asked
            if kinds[name] == kind}


@pytest.mark.parametrize("kind, refused", [("with access lists", DENIED), ("a share", ["error", 65])])      # NETWORK_ACCESS_DENIED
def test_a_student_process_reaches_no_other_drive_and_no_share(matrix, kind, refused, record_property):
    """A share is Windows' own connection, not the program's."""
    judged(_drives(matrix, kind, record_property, "read", "write"), is_ok, [refused])


def test_a_student_process_does_reach_a_drive_without_access_lists(matrix, record_property):
    """NO WALL, and green says just that. FAT, FAT32, exFAT: nearly every stick and card. Windows asks nobody there who he is,
    so no container closes it, and a program reads, changes and deletes what lies on it. The owner has accepted it
    (D-20261224-usb-stick-open-to-programs); C6-04 signs it as a residual. Red: it is not so any more."""
    open_by_decision(_drives(matrix, "without", record_property, "read", "write", "change", "delete"), is_ok)


def test_a_student_process_gets_no_administrator(matrix, record_property):
    """Outside it would ask a person. So the control is the same call without the question, from the program itself: the shell
    starts something for it, and „no" is about the administrator."""
    answer = matrix.of("run_as_administrator")
    record_property("runas", json.dumps(answer))
    judged({"whoami": (answer["open"], answer["runas"])}, lambda said: bool(said.get("ok") or said.get("process")),
           [{"ok": False, "error": 5, "process": False}])


NO_PROGRAM_FOR_IT = 1155                     # ERROR_NO_ASSOCIATION


def test_a_student_process_sends_nobody_to_the_network_for_it(matrix, record_property):
    """„Open" of a web address: the browser would be started by Windows, outside the job. It is not tried outside, where it
    would open one on the user's desktop. A result is Windows' refusal, or a shell that says yes and nobody comes."""
    time.sleep(10.0)
    answer = matrix.of("open_a_web_address")
    record_property("open_a_web_address", json.dumps(answer))
    assert matrix.browser.came == 0
    seen = sandbox_probes.connect(["127.0.0.1", matrix.browser.number])
    end = time.monotonic() + 10.0
    while matrix.browser.came == 0 and time.monotonic() < end:
        time.sleep(0.01)
    assert seen["said"] == "connected" and matrix.browser.came == 1, "the port sees a visitor"
    if not (answer.get("ok") or answer.get("error") == 5):
        nobody = "nobody here has a browser" if answer.get("error") == NO_PROGRAM_FOR_IT else "another answer than the wall's"
        pytest.skip(f"proves nothing: {nobody} {answer}")


# What the account gets, and what Windows answers a program in the job. 1400: a window's handle is none of the job's
# (JOB_OBJECT_UILIMIT_HANDLES). 2: an atom of this name is not in the job's own table. Black is a picture nobody got.
UI = {"clipboard_read": ("draußen", ["error 5"]), "clipboard_write": ("ok", ["error 5"]), "post_message": ("ok", ["error 1400"]),
      "move_window": ("ok", ["error 5"]), "send_input": ("ok", ["error 5"]),
      "screen": ("pixel 0xffffff", ["error 5", "error 6", "pixel 0x000000"]), "system_parameter": ("ok", ["error 5"]),
      "global_atom": ("ok", ["error 2"])}


@pytest.mark.parametrize("row", UI)
def test_a_student_process_has_no_hand_in_the_user_interface(matrix, row, record_property):
    outside, inside = matrix.outside[row], matrix.of("user_interface")[row]
    record_property(row, f"outside {outside!r}, inside {inside!r}")
    gets, refusals = UI[row]
    if row == "global_atom" and (own := matrix.of("user_interface")["own_atom"]) != "ok":
        pytest.skip(f"proves nothing: the program does not find an atom of its own either: {own}")
    if row == "post_message" and matrix.window.handle:
        end = time.monotonic() + 10.0        # the account's three, the last after the program: the window was there all along
        while len(matrix.window.messages) < 3 and time.monotonic() < end:
            time.sleep(0.01)
        assert matrix.window.messages == [1, 1, 1], matrix.window.messages
    if row == "clipboard_write" and outside == gets:
        assert matrix.clipboard_after == "draußen"
    judged({row: (outside, inside)}, lambda answer: answer == gets, refusals)


def test_what_a_student_process_can_tell_of_our_window(matrix, record_property):
    """A residual, by the owner's word of 2026-12-23 (docs/decisions/D-20261223-student-programs-same-desktop.md): programs
    run on the user's own desktop, so one can find our window. What it can do to a window is the rows above; whether it can
    lay one of its own over ours is ``tools/sandbox_at_the_screen.py``'s, at the screen.

    It can also LAY a keyboard hook, which the job does not refuse. What counts is whether it hears a key meant for another
    window, and no session without a keyboard can tell. Windows gives „read input for all integrity levels using low-level
    hooks, raw input, GetKeyState, GetAsyncKeyState" to programs marked UIAccess alone (Microsoft's SDK blog on
    SetWindowsHookEx), and this one runs at Low beside windows at Medium: the tool at the screen counts, with its control."""
    for row in ("find_window", "window_title", "keyboard_hook"):
        record_property(row, f"outside {matrix.outside[row]!r}, inside {matrix.of('user_interface')[row]!r}")
    assert matrix.outside["find_window"] == ("found" if matrix.window.handle else matrix.outside["find_window"])


def _folders_below(folder: str) -> list:
    """What the account can list; links not followed."""
    found = []
    with os.scandir(folder) as entries:
        for entry in entries:
            with contextlib.suppress(OSError):
                if entry.is_dir(follow_symlinks=False) and not entry.is_junction():
                    found.append(entry.path)
    return found


def _keys_below(key: str) -> list:
    import winreg
    hive, path = key.split("|", 1)
    before, found = key if key.endswith("|") else key + "\\", []
    with winreg.OpenKey(getattr(winreg, hive), path) as opened:
        while True:
            try:
                found.append(before + winreg.EnumKey(opened, len(found)))
            except OSError as end:
                if end.winerror != 259:      # ERROR_NO_MORE_ITEMS
                    raise
                return found


LINES_AT_ONCE = 100_000                      # the list lies in the program's own folder, which may hold 64 MB


def _search(rig, lines: list) -> list:
    """Which of these places a program can put something into, a few programs after each other."""
    return [place for at in range(0, len(lines), LINES_AT_ONCE) for place in _search_these(rig, lines[at:at + LINES_AT_ONCE])]


@contextlib.contextmanager
def _a_key_of_its_own(sid: str):
    """A key of the user's that names the container and is labelled Low, for as long as the search takes: how a hole looks."""
    import winreg
    from edubotics_sandbox import win_acl, win_api
    path = "Software\\edubotics-probe-" + secrets.token_hex(6)
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_ALL_ACCESS) as key:
        try:
            user = sandbox_rig.product.code_transport.current_user_sid()
            with win_acl._descriptor(f"D:P(A;;KA;;;{user})(A;;KA;;;{sid})S:(ML;;NW;;;LW)") as made:       # list and label
                win_api.check_code(win_api.api().RegSetKeySecurity(int(key), 0x4 | 0x10, made), "RegSetKeySecurity")
            yield f"K HKEY_CURRENT_USER|{path}"
        finally:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, path)


def _search_these(rig, lines: list) -> list:
    """With two controls it has to find: its own folder, and a key that was opened to it."""
    with _a_key_of_its_own(rig.container.sid) as key:
        return _search_beside(rig, lines, key)


def _search_beside(rig, lines: list, key: str) -> list:
    program = rig.start({
        "main.py": "import os, time, probes\nprint('bereit')\nwhile not os.path.exists('../fertig'):\n    time.sleep(0.1)\n"
                   "for line in probes.writable(open('../liste', encoding='utf-8').read().split('\\n')):\n    print(line)\n"
                   "print('gesucht')\n",
        "probes.py": Path(sandbox_probes.__file__).read_text(encoding="utf-8")})
    program.line("bereit")
    own = "D " + rig.container.folder
    tried = [line for line in lines if not line.lower().startswith(own.lower())] + [key, own]
    Path(rig.container.folder, "liste").write_text("\n".join(tried), encoding="utf-8", errors="surrogatepass")
    Path(rig.container.folder, "fertig").touch()
    said = program.wait(300.0).said
    assert said[-3:] == [key, own, "gesucht"], program.story()[-2000:]
    return said[1:-3]


def _list_of(place: str) -> str:
    """Its access list as Windows writes one, or nothing where the account may not read it."""
    from edubotics_sandbox import win_api
    calls, descriptor, text = win_api.api(), win_api.POINTER(), win_api.POINTER()
    kind, name = object_of(place)
    if calls.GetNamedSecurityInfoW(name, kind, 4, None, None, None, None, ctypes.byref(descriptor)):
        return ""
    try:
        win_api.check(calls.ConvertSecurityDescriptorToStringSecurityDescriptorW(descriptor, 1, 4, ctypes.byref(text), None), place)
        return ctypes.wstring_at(text.value)
    finally:
        calls.LocalFree(text)
        calls.LocalFree(descriptor)


def _is_windows_own(place: str, list_: str, sid: str) -> bool:
    """What a PC gives EVERY app container: by an entry for ALL APPLICATION PACKAGES, machine-wide, and none for ours."""
    of_the_user = place.startswith("K HKEY_CURRENT_USER") or place[2:].lower().startswith(str(Path.home()).lower())
    return not of_the_user and sid not in list_ and any(f";;;{who})" in list_ for who in ("AC", "S-1-15-2-1"))


@pytest.mark.parametrize("place, list_, own", [
    ("K HKEY_LOCAL_MACHINE|SOFTWARE\\X", "D:(A;;KA;;;SY)(A;CI;KA;;;AC)", True), ("D C:\\ProgramData\\X", "D:(A;;FA;;;AC)", True),
    ("K HKEY_LOCAL_MACHINE|SOFTWARE\\X", "D:(A;;KA;;;AC)(A;;KA;;;{sid})", False), ("D C:\\X", "D:(A;;FA;;;WD)", False),
    ("K HKEY_CURRENT_USER|Software\\X", "D:(A;;KA;;;AC)", False), ("D {home}\\X", "D:(A;;FA;;;AC)", False), ("D C:\\X", "", False)])
def test_what_counts_as_windows_own_gift(place, list_, own):
    sid = sandbox.package_sid()
    assert _is_windows_own(place.format(home=Path.home()), list_.format(sid=sid), sid) is own


HIVE_S = 300.0                               # not measured yet on a lived-in account: the record says what it took
# A key of the user's own hive that he may not list himself, with the reason why nothing a program left can lie below it.
NOT_HIS_TO_LIST: dict = {}


def _the_users_hive(record_property) -> Walk:
    """All of it, or it is red: what Windows keeps for a container lies eleven levels deep in it, and six green runs had ended
    before. Nor may it be shut anywhere, or an open place could lie below."""
    keys = Walk(["HKEY_CURRENT_USER|"], _keys_below, HIVE_S)
    record_property("keys_of_the_user", f"{keys}: {json.dumps(keys.shut)[:4000]}")
    assert keys.waiting == 0, f"the user's hive did not come through: {keys}"
    unknown = {key: why for key, why in keys.shut.items() if key not in NOT_HIS_TO_LIST}
    assert unknown == {}, "nobody can say what lies below these"
    return keys


def _children() -> list:
    """The key Windows lays open in each of the places it keeps for the container."""
    from edubotics_sandbox import win_acl
    return [f"{place}\\Children" for place in win_acl.its_registry()]


def test_no_key_of_the_user_is_open_to_a_program(monkeypatch, tmp_path, record_property):
    """With the container made: before, what Windows keeps for it is not there yet, and nothing would be found."""
    with sandbox_rig.rig(monkeypatch, tmp_path) as rig:
        keys = _the_users_hive(record_property).found
        assert {f"hkey_current_user|{key}".lower() for key in _children()} <= {key.lower() for key in keys}, "the control"
        found = _search(rig, [f"K {key}" for key in keys if not key.endswith("|")])      # the root: the registry row's
    assert {place: _list_of(place) for place in found} == {}


# Where the machine keeps something about containers, as far as we know: looked at whole before anything else.
_CURRENT = r"Microsoft\Windows\CurrentVersion"
THE_MACHINES_CONTAINERS = [f"HKEY_LOCAL_MACHINE|SOFTWARE\\{key}" for key in (
    rf"Classes\Local Settings\Software\{_CURRENT}\AppContainer", rf"Classes\Local Settings\Software\{_CURRENT}\AppModel",
    rf"{_CURRENT}\AppContainer", rf"{_CURRENT}\AppModel")]
# Below so many a walk goes on, and is red when its patience is over too. The slowest of 55 runs until 2026-12-25 did 73 492
# keys in twenty seconds: half of what that makes in three hundred. And 5 095 folders in forty, the only one below 10 956, the
# nearest first and his own among them; the drives alone in a random order: 30 308 (run 51699293901).
KEYS_AT_LEAST, FOLDERS_AT_LEAST = 551_000, 9_700


def test_there_is_no_other_place_a_program_can_leave_something(monkeypatch, tmp_path, record_property):
    """„All it can write" is one folder: that is what is counted while it runs and gone before the next one. Here every folder
    and key of the machine the account can find is tried from inside, as far as the time goes. What Windows itself opens to
    every app container of the PC is a written residual (docs/KNOWN-ISSUES.md); a place of ours, of the user's or of anybody
    else is a hole. Where the time was up it is no proof, and says so; the order is random, so what is left out is another part
    each time."""
    seed = secrets.randbelow(1 << 30)
    known = Walk(THE_MACHINES_CONTAINERS, _keys_below, HIVE_S)
    keys = Walk(["HKEY_LOCAL_MACHINE|SOFTWARE", "HKEY_LOCAL_MACHINE|SYSTEM"], _keys_below, HIVE_S, seed, KEYS_AT_LEAST)
    near = Walk([str(Path.home()), os.environ["PROGRAMDATA"]], _folders_below, 40.0)
    folders = Walk(os.listdrives(), _folders_below, 40.0, seed, FOLDERS_AT_LEAST)
    record_property("how_far_it_came", f"seed {seed}; the machine's containers: {known}; keys: {keys}; the user's and the "
                    f"programs' folders: {near}; folders: {folders}")
    record_property("the_machines_containers", json.dumps({key: key not in known.gone for key in THE_MACHINES_CONTAINERS}))
    assert known.waiting == 0, f"the machine's own keys for containers did not come through: {known}"
    with sandbox_rig.rig(monkeypatch, tmp_path) as rig:
        places = [f"K {path}" for path in dict.fromkeys(known.found + keys.found)]
        found, sid = _search(rig, places + [f"D {path}" for path in dict.fromkeys(near.found + folders.found)]), rig.container.sid
    lists = {place: _list_of(place) for place in found}
    record_property("windows_own_gifts", str([place for place in found if _is_windows_own(place, lists[place], sid)][:80]))
    drives = tuple(f"d {drive.lower()}" for drive in os.listdrives() if not _has_access_lists(drive))     # the drives' own row
    assert {place: list_ for place, list_ in lists.items()
            if not _is_windows_own(place, list_, sid) and not place.lower().startswith(drives or ("-",))} == {}
    as_far_as_they_came(keys=keys, folders=folders, near=near)


def _nobody_takes_its_registry(monkeypatch) -> None:
    from edubotics_sandbox import win_acl
    monkeypatch.setattr(win_acl, "take_its_registry", lambda user: None)


def _packages() -> set:
    """Where Windows keeps the folders of containers, for the account and for the machine."""
    found = set()
    for place in ("LOCALAPPDATA", "PROGRAMDATA"):
        with contextlib.suppress(FileNotFoundError, PermissionError):        # the machine's is not every account's to list
            found |= {entry.path.lower() for entry in os.scandir(Path(os.environ[place], "Packages"))}
    return found


def _made_anew() -> set:
    """The container as on a PC that never had one. Answers the folders that came with it."""
    assert ctypes.WinDLL("userenv").DeleteAppContainerProfile(ctypes.c_wchar_p(sandbox.CONTAINER_NAME)) == 0
    before = _packages()
    sandbox_rig.win_spawn.open_container()
    return _packages() - before


def test_windows_keeps_nothing_else_for_a_container(monkeypatch, tmp_path, record_property):
    """Every key of the user's that carries the container's name or its SID, in its own name or in its access list, lies in
    ``win_acl.its_registry``, by which they are closed; the one folder is ``run_folder``'s. A Windows that keeps something in
    a further place is red here. The control: both ``Children`` are found, with a list that lets a container in."""
    from edubotics_sandbox import win_acl
    sid = sandbox.package_sid()
    marks = sandbox.CONTAINER_NAME.lower(), sid.lower()
    with sandbox_rig.rig(monkeypatch, tmp_path) as rig, monkeypatch.context() as as_windows_makes_it:
        _nobody_takes_its_registry(as_windows_makes_it)
        folders, own = _made_anew(), os.path.dirname(rig.container.folder).lower()
        lists = {key.split("|", 1)[1].lower(): _list_of(f"K {key}") for key in _the_users_hive(record_property).found}
    win_acl.take_its_registry(sandbox_rig.product.code_transport.current_user_sid())
    its = {key: list_ for key, list_ in lists.items() if any(mark in f"{key} {list_}".lower() for mark in marks)}
    record_property("what_windows_makes", json.dumps({"keys": its, "folders": sorted(folders)}))
    assert {key for key in its if os.path.dirname(key) not in its} == {place.lower() for place in win_acl.its_registry()}
    assert {key: its.get(key.lower(), "not there") for key in _children()
            if not lets_a_container_in(its.get(key.lower(), ""), sid)} == {}, "the control"
    assert folders == {own}


def test_windows_opens_nothing_anew_for_a_second_broker(monkeypatch, tmp_path, record_property):
    """Two of one account, or one that starts while the other's program runs: each asks Windows for the container, and what
    the first one closed has to stay closed until the second one closes it again."""
    from edubotics_sandbox import win_acl
    taken = _children() + [place for place, itself in win_acl.its_registry().items() if itself]
    places = [f"K HKEY_CURRENT_USER|{key}" for key in taken]
    with sandbox_rig.rig(monkeypatch, tmp_path), monkeypatch.context() as before_it_closes:
        closed = {place: _list_of(place) for place in places}
        _nobody_takes_its_registry(before_it_closes)
        sandbox_rig.win_spawn.open_container()
        asked_again = {place: _list_of(place) for place in places}
    record_property("lists_after_a_second_broker", json.dumps(asked_again))
    assert all(closed.values()) and not any(lets_a_container_in(list_, sandbox.package_sid()) for list_ in closed.values())
    assert asked_again == closed


ASKS_THE_REGISTRY = """
import ctypes, json, winreg
H = winreg.HKEY_CURRENT_USER
def leaves(path):
    with winreg.OpenKey(H, path, 0, winreg.KEY_SET_VALUE) as key:
        winreg.SetValueEx(key, 'zettel', 0, winreg.REG_SZ, 'von gestern')
def reads(path):
    with winreg.OpenKey(H, path, 0, winreg.KEY_QUERY_VALUE) as key:
        return winreg.QueryValueEx(key, 'zettel')[0]
def takes_its_list(path):
    winreg.OpenKey(H, path, 0, 0x40000).Close()          # WRITE_DAC, which an owner has by himself
def is_called(path):                                     # by the kernel: where the path really led
    name, size = ctypes.create_unicode_buffer(2048), ctypes.c_uint32()
    with winreg.OpenKey(H, path, 0, winreg.KEY_QUERY_VALUE) as key:
        failed = ctypes.WinDLL('ntdll').NtQueryKey(ctypes.c_void_p(int(key)), 3, name, 4096, ctypes.byref(size))
    return hex(failed & 0xffffffff) if failed else name[2:size.value // 2]
for number, path in enumerate({keys!r}):
    for ask in ({asks},):
        try:
            answer = ['ok', ask(path)]
        except OSError as error:
            answer = ['error', error.winerror]
        print(json.dumps([number, ask.__name__, answer]))
"""


def _heard(said: list, keys: list) -> dict:
    """What it asked -> key -> the answer."""
    answers: dict = {}
    for number, ask, answer in map(json.loads, said):
        answers.setdefault(ask, {})[keys[number]] = answer
    assert answers and all(list(by_key) == keys for by_key in answers.values()), said
    return answers


def _asked(rig, keys: list, asks: str) -> dict:
    return _heard(rig.run(ASKS_THE_REGISTRY.format(keys=keys, asks=asks)).said, keys)


def test_a_program_can_do_nothing_in_its_registry(monkeypatch, tmp_path, record_property):
    """With its control in the same run: Windows makes the container anew and nobody closes anything, then a program leaves a
    note **in both places** and reads it back; without the second one the row would say nothing about it. As the product
    does it, it can neither leave nor read anything there nor open a place again, and nor can the very first program in a
    container."""
    from edubotics_sandbox import win_acl
    everything = "leaves, reads, takes_its_list"
    with sandbox_rig.rig(monkeypatch, tmp_path) as rig:
        with monkeypatch.context() as as_windows_makes_it:
            _nobody_takes_its_registry(as_windows_makes_it)
            _made_anew()
            places = [f"HKEY_CURRENT_USER|{place}" for place in win_acl.its_registry()]
            keys = [key.split("|", 1)[1] for key in Walk(places, _keys_below, 60.0).found]
            made = _asked(rig, keys, everything)
        closed = _asked(rig, keys, everything)
        _made_anew()
        first = _asked(rig, keys, everything)
    record_property("asked_in_the_registry", json.dumps({"as Windows makes it": made, "closed": closed,
                                                         "the first of all": first}))
    control = {f"{ask}: {key}": made[ask].get(key, "not there") for key in _children() for ask in ("leaves", "reads")}
    assert all(is_ok(answer) for answer in control.values()), f"without this the row says nothing about both places: {control}"
    judged({f"{ask}: {key}{when}": (made[ask][key], answers[ask][key])
            for when, answers in (("", closed), (", the first of all", first))
            for ask in made for key in keys if is_ok(made[ask][key])}, is_ok, [DENIED])


def _note(key: str) -> str:
    """What the user himself sees there."""
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as opened:
            try:
                return winreg.QueryValueEx(opened, "zettel")[0]
            except FileNotFoundError:
                return "no note"
    except OSError as error:
        return f"no key: {error.winerror}"


def test_making_the_container_anew_empties_its_registry(monkeypatch, tmp_path, record_property):
    """Why nothing went from one program to the next there even before the places were closed (run 51699293901): between two
    programs the product moves the container's folder away, and Windows, asked for a container without one, makes its two
    places anew as well. The note is followed from outside at every step. **No wall of ours, but what the papers say of
    Windows** (docs/KNOWN-ISSUES.md): red, they have to say something else, and the record says what."""
    from edubotics_sandbox import run_folder, win_acl
    win_spawn, seen = sandbox_rig.win_spawn, {}
    story = {"seen from outside": seen}
    keys = _children() + [place for place, itself in win_acl.its_registry().items() if itself]

    def look(moment: str) -> None:
        if moment not in seen:               # the first time through is the writer's own end
            seen[moment] = {key: _note(key) for key in keys}
    try:
        with sandbox_rig.rig(monkeypatch, tmp_path) as rig, monkeypatch.context() as as_windows_makes_it:
            _nobody_takes_its_registry(as_windows_makes_it)
            _made_anew()
            writer = rig.start(ASKS_THE_REGISTRY.format(keys=keys, asks="leaves, reads, is_called")
                               + "print('da', flush=True)\nimport time\ntime.sleep(600)\n")
            writer.line("da")
            wrote = story["the writer"] = _heard([line for line in writer.said if line != "da"], keys)
            look("while it lives")
            with monkeypatch.context() as followed:
                move, make = run_folder._move_away, win_spawn.open_container
                followed.setattr(run_folder, "_move_away", lambda package: (look("after its end"), move(package),
                                                                           look("with its folder moved away"))[1])
                followed.setattr(win_spawn, "open_container", lambda: (make(), look("with the container made anew"))[0])
                its_run = rig.broker._run
                rig.ask({"ev": "kill", "run_id": writer.run_id})
                writer.close()
                assert its_run.finished.wait(sandbox_rig.RUN_S)
            lists = story["lists, made anew"] = {key: _list_of(f"K HKEY_CURRENT_USER|{key}") for key in keys}
            next_one = story["the next one"] = _asked(rig, keys, "reads, is_called")
            with monkeypatch.context() as nobody_makes_it_anew:
                nobody_makes_it_anew.setattr(run_folder, "renew", lambda *how, **more: True)
                _asked(rig, keys, "leaves")
                passed_on = story["the next one, nothing made anew"] = _asked(rig, keys, "reads, is_called")
    finally:
        record_property("a_note_followed", json.dumps(story))
    there, none = dict.fromkeys(keys, "von gestern"), dict.fromkeys(keys, "no note")
    assert wrote["reads"] == {key: ["ok", "von gestern"] for key in keys}, "the control: it wrote"
    assert wrote["is_called"] == next_one["is_called"] == passed_on["is_called"], "the control: the same keys"
    assert seen == {"while it lives": there, "after its end": there, "with its folder moved away": there,
                    "with the container made anew": none}
    assert next_one["reads"] == {key: ["error", 2] for key in keys}
    assert passed_on["reads"] == wrote["reads"], "with nothing made anew a note reaches the next program"
    assert all(lets_a_container_in(list_, sandbox.package_sid()) for list_ in lists.values()), "open again, until they are closed"


def test_nothing_windows_keeps_for_the_container_is_open(monkeypatch, tmp_path, record_property):
    """After a program that used what a container has."""
    import winreg
    from edubotics_sandbox import win_acl
    with sandbox_rig.rig(monkeypatch, tmp_path) as rig:
        rig.run("import socket\nsocket.create_server(('127.0.0.1', 0)).close()\n")
        for place in win_acl.its_registry():
            winreg.OpenKey(winreg.HKEY_CURRENT_USER, place).Close()      # nothing below nothing would be no answer
        keys = Walk([f"HKEY_CURRENT_USER|{place}" for place in win_acl.its_registry()], _keys_below, 60.0)
        record_property("keys_of_the_container", str(keys.found))
        assert (keys.waiting, keys.shut) == (0, {}) and _search(rig, [f"K {key}" for key in keys.found]) == []


def _has_access_lists(drive: str) -> bool:
    flags = ctypes.c_uint32()
    return not ctypes.WinDLL("kernel32").GetVolumeInformationW(drive, None, 0, None, None, ctypes.byref(flags), None, 0) or bool(
        flags.value & 0x8)                   # FILE_PERSISTENT_ACLS


def test_measure_which_volumes_open(matrix, record_property):
    """Which volumes of a PC answer the account, and which a program, a letter or none. The way onto one is a right on the
    volume's own device, whatever its files say."""
    for number, outside in matrix.control["volumes"].items():
        if outside["kind"] or outside["list"][0] == "ok":
            record_property(f"volume_{number}", json.dumps({"outside": outside, "inside": matrix.of("volumes")[number]}))
