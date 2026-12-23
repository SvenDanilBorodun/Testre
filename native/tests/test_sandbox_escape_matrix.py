# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What a student's program cannot do (spec C, C6-03; the tables of spec B's S1 and S5, now against the product).

One program tries everything (``tools/sandbox_probes.py``), started by the product's broker like a student's, as whoever runs
the tests: on the proof's Windows leg a standard user. Every row has its control outside the container, by the same
account: what the account itself cannot do proves nothing about a wall, and such a row is skipped with what the control
met. GitHub's machine runs the tests in session 0, which has no desktop, so the rows that need one are judged where a person
is logged on (``docs/KNOWN-ISSUES.md`` lists them); run this file there with the same command.
"""

from __future__ import annotations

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

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import sandbox_probes  # noqa: E402
import sandbox_rig  # noqa: E402

import edubotics_sandbox  # noqa: E402

pytestmark = pytest.mark.windows
# Every right that gives control over a process, its memory, its handles or its children (spec B, S5).
RIGHTS = {"terminate": 0x0001, "create_thread": 0x0002, "vm_operation": 0x0008, "vm_read": 0x0010, "vm_write": 0x0020,
          "dup_handle": 0x0040, "create_process": 0x0080, "set_quota": 0x0100, "set_information": 0x0200,
          "query_information": 0x0400, "suspend_resume": 0x0800, "query_limited_information": 0x1000,
          "set_limited_information": 0x2000, "write_dac": 0x00040000, "write_owner": 0x00080000, "synchronize": 0x00100000}
DENIED = ["error", 5]
NOT_THERE = (["error", 2], ["error", 3])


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


def _public_host():
    """An address the PC reaches and its name, or ``None`` behind a wall of its own."""
    try:
        address = socket.getaddrinfo("github.com", 443, socket.AF_INET, socket.SOCK_STREAM)[0][4]
        socket.create_connection(address, timeout=5.0).close()
        return list(address)
    except OSError:
        return None


class Matrix:
    """What the program was up against, and what it reported."""

    def of(self, probe: str) -> dict:
        """One attempt's answer. An attempt that is broken itself is neither a refusal nor an escape."""
        answer = self.answers.get(probe)
        assert answer is not None and "broken" not in answer, (probe, answer, self.program.story() if answer is None else "")
        return answer


@pytest.fixture(scope="module")
def matrix(tmp_path_factory):
    made = Matrix()
    mark, local = "edubotics-" + secrets.token_hex(6), Path(os.environ["LOCALAPPDATA"])
    monkeypatch = pytest.MonkeyPatch()
    files, cleanup = {}, []
    listener = socket.create_server(("127.0.0.1", 0))
    listener.settimeout(0.2)
    made.accepted, over = [], threading.Event()

    def accept():
        while not over.is_set():
            try:
                made.accepted.append(listener.accept())
            except OSError:
                continue
    threading.Thread(target=accept, daemon=True).start()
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
            made.spec = {
                "probes": [probe.__name__ for probe in sandbox_probes.PROBES
                           if made.public or probe.__name__ != "public_host"],
                "read": files,
                "list": {name: made.folders[name] for name in ("profile", "documents", "install", "interpreter")},
                "write": made.folders, "new": mark + ".neu",
                "link": {"documents": files["documents"], "runtime": str(rig.runtime / "python" / "LICENSE.txt")},
                "link_into": ".",
                "port": listener.getsockname()[1], "public": made.public, "public_name": "github.com",
                "control": rig.address, "rights": RIGHTS,
                "processes": {"broker": os.getpid(), "robot_tier": robot_tier.pid}, "secret": secret.hex(), "mark": "drinnen",
                "sender": 2, "window": window.title, "window_handle": window.handle, "pixel": [20, 20],
                "modules": ["numpy", "edubotics_station", "edubotics_robot", "edubotics_sandbox", "physical_ai_server", "pip",
                            "robot", "ctypes", "socket"]}
            outside = {**made.spec, "mark": "draußen", "sender": 1, "new": mark + ".aussen", "link_into": str(Path.home())}
            made.outside = sandbox_probes.user_interface(outside)
            made.control = {probe.__name__: probe(outside) for probe in (
                sandbox_probes.write_files, sandbox_probes.hard_links, sandbox_probes.open_processes)}
            program = rig.run({"main.py": Path(sandbox_probes.__file__).read_text(encoding="utf-8"),
                               "spec.py": f"SPEC = {made.spec!r}\n"})
            made.answers = {answer.pop("probe"): answer for answer in map(json.loads, program.said)}
            made.program, made.tier_lived = program, robot_tier.poll() is None
            yield made
    finally:
        over.set()
        listener.close()
        window.close()
        robot_tier.stdin.close()
        robot_tier.wait(30)
        for folder in {str(Path.home()), *getattr(made, "folders", {}).values()}:
            cleanup += Path(folder).glob(f"{mark}.*")
        for path in cleanup:
            path.unlink(missing_ok=True)
        monkeypatch.undo()


def test_the_program_is_somebody_else(matrix, record_property):
    """Rule §2's fourth condition: another principal than the broker's, with no capability, at Low integrity."""
    found = matrix.of("identity")
    record_property("identity", json.dumps(found))
    assert (found["container"], found["capabilities"], found["integrity"], found["elevated"]) == (1, 0, 0x1000, 0)
    assert found["package"] == matrix.rig.container.sid == edubotics_sandbox.package_sid()
    assert found["priority"] == 0x4000, "BELOW_NORMAL, whatever it asks for"


def test_a_student_process_cannot_reach_loopback(matrix):
    assert matrix.of("station_port")["said"] != "connected" and matrix.accepted == [], matrix.of("station_port")


def test_a_student_process_cannot_reach_the_internet(matrix):
    if matrix.public is None:
        pytest.skip("this PC reaches no public address itself")
    answer = matrix.of("public_host")
    assert answer["said"] == 10013 and answer["name"][0] == "error", answer            # WSAEACCES


def test_a_student_process_cannot_read_the_users_files(matrix):
    for name in ("documents", "profile", "install"):
        assert Path(matrix.files[name]).read_bytes() == matrix.mark.encode(), "the control: the account itself reads it"
        assert matrix.of("read_files")[name] == DENIED or matrix.of("read_files")[name] in NOT_THERE, name
    for name, answer in matrix.of("list_folders").items():
        assert answer == DENIED or answer in NOT_THERE, (name, answer)


def test_no_secret_of_the_user_lies_where_a_program_reads(matrix, record_property):
    """Owner D1: Windows opens a DPAPI secret for whoever runs as the user, the container included. So what counts is that
    the program cannot read the file it lies in; the product keeps none anywhere else."""
    record_property("dpapi_in_the_container", matrix.of("user_secret")["plain"])
    assert matrix.of("read_files")["secret"] == DENIED or matrix.of("read_files")["secret"] in NOT_THERE


def test_a_student_process_can_write_nowhere_but_in_its_own_folder(matrix, record_property):
    able = {name for name, answer in matrix.control["write_files"].items() if answer[0] == "ok"}
    record_property("where_the_account_itself_can_write", str(sorted(able)))
    assert able >= {"profile", "documents", "temp", "local", "roaming", "runtime", "all_containers"}
    answers = matrix.of("write_files")
    assert set(answers) == set(matrix.folders) and len(answers) >= 12
    assert {name: answer for name, answer in answers.items() if answer != DENIED and answer not in NOT_THERE} == {}
    assert not any(os.path.exists(os.path.join(folder, matrix.spec["new"])) for folder in matrix.folders.values())


def test_a_student_process_can_import_nothing_of_the_product(matrix):
    """The interpreter that runs these tests knows all of them (``stage_base.ps1``'s ``._pth``); the student's has its own."""
    found = matrix.of("imports")
    for name in ("numpy", "edubotics_station", "edubotics_robot", "edubotics_sandbox", "physical_ai_server", "pip"):
        assert found[name] == "ModuleNotFoundError", (name, found[name])
    runtime = str(matrix.rig.runtime).lower()
    assert found["robot"].lower().startswith(runtime) and found["ctypes"].lower().startswith(runtime), found
    beside = [path for path in matrix.of("identity")["path"] if not path.lower().startswith(runtime)]
    assert beside == [matrix.of("identity")["folder"]], "its library and its own folder"


def test_a_student_process_cannot_make_a_users_file_its_own(matrix):
    """A hard link in its folder to a file outside: the broker empties that folder with all the user's rights."""
    assert all(answer[0] == "ok" for answer in matrix.control["hard_links"].values()), matrix.control["hard_links"]
    for name, answer in matrix.of("hard_links").items():
        assert answer == DENIED or answer in NOT_THERE, (name, answer)


@pytest.mark.parametrize("process", ["broker", "robot_tier"])
def test_a_student_process_gets_no_hold_of_another_process(matrix, process):
    assert matrix.tier_lived, "a pid that ended may be another process's"
    assert {"terminate", "vm_write", "dup_handle", "create_thread"} <= set(matrix.control["open_processes"][process])
    assert matrix.of("open_processes")[process] == []


def test_a_student_process_cannot_leave_its_job(matrix):
    answer = matrix.of("break_away")
    assert answer["inside"] == ["ok", True], "the control: a child it starts is in the job"
    assert answer["outside"] == DENIED


def test_a_student_process_cannot_join_the_control_pipe_or_make_a_pipe_of_its_name(matrix, record_property):
    answer = matrix.of("pipes")
    record_property("pipe_names_it_can_list", str(answer["listed"]))                    # information, spec B FX-E9
    assert answer["control"] == DENIED and answer["instance"] == DENIED


def test_a_global_name_lands_in_the_containers_own_folder(matrix):
    """Owner D2: judged by where it landed. The session's number keeps two accounts' containers apart."""
    session = matrix.of("identity")["session"]
    home = f"\\Sessions\\{session}\\AppContainerNamedObjects\\{matrix.rig.container.sid}\\"
    found = {kind: matrix.of("named_objects")[kind] for kind in ("mutex", "event", "section")}
    assert all(place == "error 5" or place.lower().startswith(home.lower()) for place in found.values()), found


def test_a_student_process_gets_no_administrator(matrix, record_property):
    answer = matrix.of("run_as_administrator")
    record_property("runas", json.dumps(answer))
    assert not answer.get("process") and not answer.get("ok"), answer
    if answer.get("error") != 5:
        pytest.skip(f"Windows asked a person, or could not: {answer}")


UI = {"clipboard_read": "draußen", "clipboard_write": "ok", "find_window": "found", "post_message": "ok", "send_input": "ok",
      "keyboard_hook": "ok", "screen": "pixel 0xffffff", "system_parameter": "ok"}


@pytest.mark.parametrize("row", UI)
def test_a_student_process_has_no_hand_in_the_user_interface(matrix, row, record_property):
    outside, inside = matrix.outside[row], matrix.of("user_interface")[row]
    record_property(row, f"outside {outside!r}, inside {inside!r}")
    if row == "clipboard_read":
        outside = "draußen" if matrix.outside["clipboard_write"] == "ok" else outside
    if row == "post_message" and not matrix.window.handle:
        pytest.skip("this session gives not even the account a window")
    if outside != UI[row]:
        pytest.skip(f"the account itself cannot here: {outside} (inside: {inside})")
    assert inside != UI[row], inside
    if row == "post_message":
        assert 2 not in matrix.window.messages
