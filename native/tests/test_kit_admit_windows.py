# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What the choice of a calibration relies on, by the real Windows (spec C, C4-11): one handle, folders nobody can exchange, an
open that never comes back, three hundred accounts. As the leg's standard user; what two accounts do to each other is
``test_kit_acl_two_accounts.py``'s.
"""

from __future__ import annotations

import contextlib
import ctypes
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))
sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
from edubotics_proc import kit_calib  # noqa: E402
from edubotics_station import ports  # noqa: E402

pytestmark = pytest.mark.windows
OPLOCK_LEVEL_1 = 0x00090000                      # FSCTL_REQUEST_OPLOCK_LEVEL_1: its holder is asked before anybody else opens


@pytest.fixture
def me() -> str:
    return ports.user_sid()


def folder_of(root: Path, name: str, me: str) -> Path:
    """A calibration folder with owner and list as the product makes them."""
    (root / "calib").mkdir(parents=True, exist_ok=True)
    path = root / "calib" / name
    kit_calib.SYSTEM.make_folder(path, f"O:{me}" + kit_calib.PRIVATE_SDDL.format(sid=me) + kit_calib.OTHERS_READ_SDDL)
    (path / kit_calib.CALIBRATION).mkdir()
    return path


def put(folder: Path, at: str, seen=()) -> str:
    record = {"created_utc": at}
    (folder / kit_calib.CALIBRATION / "arm_check.json").write_text(json.dumps(record))
    (folder / kit_calib.CALIBRATION / kit_calib.SEEN).write_text(json.dumps({"v": 1, "seen": list(seen), "holds": None, "code": ""}))
    return kit_calib.fingerprint(record)


@contextlib.contextmanager
def opened(path, access: int, sharing: int, flags: int = 0x02000000):
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateFileW.restype = ctypes.c_void_p
    kernel32.CreateFileW.argtypes = (ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32,
                                     ctypes.c_uint32, ctypes.c_void_p)
    kernel32.CloseHandle.argtypes = (ctypes.c_void_p,)
    handle = kernel32.CreateFileW(str(path), access, sharing, None, 3, flags, None)
    if handle in (None, ctypes.c_void_p(-1).value):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        yield handle
    finally:
        kernel32.CloseHandle(handle)


def test_records_are_read_from_the_real_disk(tmp_path, me, record_property):
    first = put(folder_of(tmp_path, me, me), "2030-01-01T00:00:00Z")
    put(folder_of(tmp_path, f"{me}.2", me), "2020-01-01T00:00:00Z", seen=[first])
    found = kit_calib.survey(tmp_path / "calib")
    assert found.unread == {} and [record.folder for record in kit_calib.originals(found.records)] == [f"{me}.2", me]
    record_property("a_file", kit_calib.described(tmp_path / "calib" / me / kit_calib.CALIBRATION / "arm_check.json"))


def test_a_folder_that_is_looked_into_cannot_be_exchanged(tmp_path, me, record_property):
    """Its owner is the attacker: he may rename and delete it at any other time."""
    folder = folder_of(tmp_path, me, me)
    put(folder, "2030-01-01T00:00:00Z")
    inside = folder / kit_calib.CALIBRATION
    with kit_calib.SYSTEM.held(folder), kit_calib.SYSTEM.held(inside):
        for path in (inside, folder):
            with pytest.raises(PermissionError) as refused:
                os.rename(path, str(path) + "-away")
            record_property(f"rename_of_{path.name[:11]}", refused.value.winerror)
        (inside / "mat_check_last.json").write_text("{}")
        os.replace(inside / "mat_check_last.json", inside / "x.json")
    os.rename(inside, str(inside) + "-away")
    os.rename(folder, str(folder) + "-away")


def test_a_link_in_the_place_of_the_folder_inside_is_not_followed(tmp_path, me):
    first, second = folder_of(tmp_path, me, me), folder_of(tmp_path, f"{me}.2", me)
    put(first, "2030-01-01T00:00:00Z")
    (second / kit_calib.CALIBRATION).rmdir()
    subprocess.run(["cmd", "/c", "mklink", "/J", str(second / kit_calib.CALIBRATION), str(first / kit_calib.CALIBRATION)],
                   check=True, capture_output=True)
    assert (second / kit_calib.CALIBRATION / "arm_check.json").exists(), "the link leads there"
    found = kit_calib.survey(tmp_path / "calib")
    assert [record.folder for record in found.records] == [me] and found.unread == {}


def test_the_folder_the_store_writes_in_is_mended(tmp_path, me):
    """Opened to everybody in „Sicherheit“: closed again, and what lies in it with it. A link in its place: another name."""
    folder = folder_of(tmp_path, me, me)
    put(folder, "2030-01-01T00:00:00Z")
    inside, elsewhere = folder / kit_calib.CALIBRATION, tmp_path / "elsewhere"
    subprocess.run(["icacls", str(inside), "/grant", "*S-1-5-32-545:(OI)(CI)M"], check=True, capture_output=True)
    assert kit_calib.survey(tmp_path / "calib").records == []
    assert kit_calib.ensure_own_folder(tmp_path, me, True) == folder
    assert [record.created_utc for record in kit_calib.survey(tmp_path / "calib").records] == ["2030-01-01T00:00:00Z"]
    assert kit_calib.file_verdict(inside / "arm_check.json", me) == "ok"
    os.rename(inside, elsewhere)
    subprocess.run(["cmd", "/c", "mklink", "/J", str(inside), str(elsewhere)], check=True, capture_output=True)
    assert kit_calib.ensure_own_folder(tmp_path, me, True) == folder and not os.path.lexists(inside)
    assert (elsewhere / "arm_check.json").exists() and [name for name in os.listdir(folder) if ".untrusted-" in name]


def test_a_file_somebody_has_for_himself_is_asked_for_again(tmp_path, me, monkeypatch, record_property):
    folder = folder_of(tmp_path, me, me)
    put(folder, "2030-01-01T00:00:00Z")
    path = folder / kit_calib.CALIBRATION / "arm_check.json"
    monkeypatch.setattr(kit_calib, "PATIENCE_S", 0.3)
    with opened(path, 0x80000000, 0):
        began = time.monotonic()
        found = kit_calib.survey(tmp_path / "calib")
        assert found.unread == {me: "PermissionError 32"} and 0.3 <= time.monotonic() - began < 5
        monkeypatch.setattr(kit_calib, "PATIENCE_S", 30.0)
        waiting = threading.Thread(target=lambda: found.records.extend(kit_calib.survey(tmp_path / "calib").records))
        waiting.start()
        time.sleep(0.3)
        assert waiting.is_alive()
    waiting.join(30)
    assert [record.folder for record in found.records] == [me]
    subprocess.run(["icacls", str(path), "/deny", f"*{me}:(R)"], check=True, capture_output=True)
    began = time.monotonic()
    assert kit_calib.survey(tmp_path / "calib").unread == {me: "PermissionError 5"} and time.monotonic() - began < 5, "a refusal does not pass"
    record_property("denied_after_s", round(time.monotonic() - began, 3))


def test_an_open_that_waits_for_somebody_s_oplock_is_left_behind(tmp_path, me, monkeypatch, record_property):
    """Whoever holds an oplock on his own file is asked before Windows opens it for another, and may take his time."""
    folder, other = folder_of(tmp_path, me, me), folder_of(tmp_path, f"{me}.2", me)
    put(folder, "2030-01-01T00:00:00Z")
    put(other, "2020-01-01T00:00:00Z")
    monkeypatch.setattr(kit_calib, "ANSWER_S", 0.5)

    class Overlapped(ctypes.Structure):
        _fields_ = [("internal", ctypes.c_void_p), ("high", ctypes.c_void_p), ("offset", ctypes.c_uint64), ("event", ctypes.c_void_p)]
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.DeviceIoControl.argtypes = (ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p,
                                         ctypes.c_uint32, ctypes.c_void_p, ctypes.POINTER(Overlapped))
    waiting = Overlapped()
    with opened(folder / kit_calib.CALIBRATION / "arm_check.json", 0x80000000, 7, 0x40000000) as handle:     # FILE_FLAG_OVERLAPPED
        assert not kernel32.DeviceIoControl(handle, OPLOCK_LEVEL_1, None, 0, None, 0, None, ctypes.byref(waiting))
        assert ctypes.get_last_error() == 997, "ERROR_IO_PENDING: the oplock is held"
        began = time.monotonic()
        found = kit_calib.survey(tmp_path / "calib")
        record_property("the_survey_took_s", round(time.monotonic() - began, 3))
        assert found.unread == {me: "TimeoutError no answer"} and [record.folder for record in found.records] == [f"{me}.2"]
        assert 0.5 <= time.monotonic() - began < 10
    assert kit_calib.survey(tmp_path / "calib").unread == {}


def test_what_a_reader_does_to_a_writer(tmp_path, record_property):
    """Whether the file somebody has open can be replaced: by our look, which shares everything, and by Python's own ``open``,
    which today's store reads with. Written into the leg's record; the first is what the choice relies on."""
    path, new = tmp_path / "arm_check.json", tmp_path / "new"
    answers = {}
    for what, access, sharing in (("shared for deleting", 0x80000000, 7), ("as Python opens it", 0x80000000, 3),
                                  ("asked for its attributes", 0x80, 7)):
        path.write_text("old")
        new.write_text("new")
        with opened(path, access, sharing):
            try:
                os.replace(new, path)
                answers[what] = "replaced"
            except OSError as error:
                answers[what] = f"refused, {error.winerror}"
        record_property(what.replace(" ", "_"), answers[what])
    assert answers["as Python opens it"].startswith("refused")


def numbered(number: int) -> dict:
    import calibrations  # noqa: F401 - the server package's place

    from physical_ai_server.workflow import scene_fixture
    from physical_ai_server.workflow.autocal import store

    return dict.fromkeys(store.REQUIRED_KEYS, 0.0) | {
        "v": store.FORMAT_VERSION, "fixture_id": scene_fixture.FIXTURE_ID, "contract_hash": scene_fixture.contract_hash(),
        "profile_id": "v1_studio", "target_removed": False, "rms": number}


def test_the_node_s_own_readers_stop_no_write_of_the_store(tmp_path, monkeypatch, record_property):
    """The node reads its calibration once a second, and Windows replaces no file somebody has open. Four threads that do
    nothing else: with the store's turns every write succeeds; without them they do stop one, or this would show nothing."""
    first = numbered(0)
    from physical_ai_server.workflow.autocal import store

    ours, over, reads = store.Store(str(tmp_path)), threading.Event(), [0]
    ours.write(first)

    def read():
        while not over.is_set():
            reads[0] += ours.read_baseline("v1_studio").status == "ok"
    threads = [threading.Thread(target=read) for _ in range(4)]
    for thread in threads:
        thread.start()
    try:
        began = time.monotonic()
        for number in range(1, 301):
            ours.write(numbered(number))
            assert ours.read("v1_studio").data["rms"] == number
        record_property("a_write_between_four_readers_s", round((time.monotonic() - began) / 300, 4))
        assert reads[0] > 0
        with monkeypatch.context() as patch:
            patch.setattr(store, "_files", contextlib.nullcontext())
            for number in range(1, 5001):
                try:
                    ours.write(numbered(number))
                except PermissionError as error:
                    record_property("without_turns_write_number", number)
                    assert error.winerror == 5
                    break
            else:
                pytest.fail("5000 writes and no reader was ever in the way: the turns prove nothing here")
    finally:
        over.set()
        for thread in threads:
            thread.join(30)


def test_another_program_s_reader_is_waited_for_or_told(tmp_path, record_property):
    """A scanner, a backup: with time given to the thread the store waits, and no reader of ours waits with it; without, the old
    one stands and the caller knows."""
    first = numbered(1)
    from physical_ai_server.utils import platform_compat
    from physical_ai_server.workflow.autocal import store

    ours = store.Store(str(tmp_path))
    ours.write(first)
    reader = subprocess.Popen(
        [sys.executable, "-c", "import sys\nwith open(sys.argv[1]): print('open', flush=True); sys.stdin.read(1)", ours.path],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        assert reader.stdout.readline().strip() == "open"
        with pytest.raises(PermissionError):
            ours.write(numbered(2))
        with pytest.raises(PermissionError):
            ours.retire_arm_check()
        assert ours.read("v1_studio").data["rms"] == 1 and os.listdir(Path(ours.path).parent) == ["arm_check.json"]
        third = numbered(3)

        def wait():
            with platform_compat.patience(60):
                ours.write(third)
        writer = threading.Thread(target=wait)
        writer.start()
        longest, reads, end = 0.0, 0, time.monotonic() + 3.0
        while time.monotonic() < end:
            began = time.perf_counter()
            assert ours.read("v1_studio").data["rms"] == 1
            longest, reads = max(longest, time.perf_counter() - began), reads + 1
        assert writer.is_alive(), "it waits all the while"
        record_property("reads_beside_a_waiting_writer", reads)
        record_property("the_longest_of_them_s", round(longest, 4))
        reader.communicate("x", timeout=30)
        writer.join(60)
        assert ours.read("v1_studio").data["rms"] == 3 and longest < 1.0
    finally:
        reader.kill()
        reader.wait(30)


def test_an_arm_check_that_was_waiting_when_the_robot_was_stopped_is_taken_by_the_next_start(tmp_path, me):
    """Another program has the old one open, the store waits, and its process is ended there, as „Stoppen“ ends the tier."""
    import calibrations
    from edubotics_robot import kit_state

    folder = folder_of(tmp_path, me, me)
    inside, first, second = folder / kit_calib.CALIBRATION, calibrations.an_arm_check("2030-01-01T00:00:00Z"), calibrations.an_arm_check(
        "2020-01-01T00:00:00Z")                              # by the clock the new one is the older one
    from physical_ai_server.workflow.autocal import store

    ours = store.Store(str(folder))
    ours.write(first)
    kit_state.Account(folder, calibrations.V1).choose()
    (tmp_path / "second").write_text(json.dumps(second))
    with open(ours.path, "rb"):
        child = subprocess.Popen([sys.executable, "-c", """if True:
            import json, sys
            sys.path.insert(0, sys.argv[1])
            from physical_ai_server.utils import platform_compat
            from physical_ai_server.workflow.autocal import store
            with platform_compat.patience(60):
                store.Store(sys.argv[2]).write(json.load(open(sys.argv[3])))""", str(calibrations.SERVER), str(folder),
                                  str(tmp_path / "second")])
        try:
            end = time.monotonic() + 60
            while time.monotonic() < end and child.poll() is None and not [
                    name for name in os.listdir(inside) if kit_calib.WAITING.fullmatch(name)]:
                time.sleep(0.05)
            time.sleep(1.0)
            assert child.poll() is None, "it waits"
        finally:
            child.kill()
            child.wait(30)
    assert ours.read(calibrations.V1).data == first
    word = kit_state.Account(folder, calibrations.V1).choose()
    assert (word["code"], word["created_utc"]) == ("own", second["created_utc"]) and ours.read(calibrations.V1).data == second
    assert sorted(name.partition("-")[0] for name in os.listdir(inside)) == ["arm_check.json", "arm_check.superseded", "seen.json"]


# Another program: opens the file its pattern finds, as soon as it is there, by the given access and sharing, says so, and has
# it until its stdin ends.
HOLDS = """if True:
    import ctypes, glob, sys, time
    folder, pattern, access, sharing = sys.argv[1], sys.argv[2], int(sys.argv[3], 0), int(sys.argv[4], 0)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateFileW.restype = ctypes.c_void_p
    kernel32.CreateFileW.argtypes = (ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32,
                                     ctypes.c_uint32, ctypes.c_void_p)
    end = time.monotonic() + 60
    while time.monotonic() < end:
        for path in glob.glob(pattern, root_dir=folder, include_hidden=True):
            handle = kernel32.CreateFileW(folder + chr(92) + path, access, sharing, None, 3, 0x80, None)
            if handle not in (None, ctypes.c_void_p(-1).value):
                print("held", path, flush=True)
                sys.stdin.read()
                sys.exit()
        time.sleep(0.002)"""


@contextlib.contextmanager
def another_program(folder: Path, pattern: str, access: int, sharing: int):
    child = subprocess.Popen([sys.executable, "-c", HOLDS, str(folder), pattern, hex(access), hex(sharing)],
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        yield child
    finally:
        with contextlib.suppress(OSError):
            child.stdin.close()
        child.wait(30)
        child.stdout.close()


# A start in a process of its own, as the robot tier's: nobody has read or written a calibration in it yet. What it says, and what
# the store then answers.
STARTS = """if True:
    import json, sys
    from pathlib import Path
    sys.path[:0] = json.loads(sys.argv[1])
    import calibrations
    from edubotics_robot import kit_state
    from physical_ai_server.workflow.autocal import store
    word = kit_state.Account(Path(sys.argv[2]), calibrations.V1).choose()
    arm, skip = (read(calibrations.V1) for read in (store.Store(sys.argv[2]).read, store.Store(sys.argv[2]).read_camera_only))
    print(json.dumps([word, arm.status, skip.status, (arm.data or skip.data or {}).get("created_utc")]))"""


def a_start(folder: Path) -> list:
    done = subprocess.run([sys.executable, "-c", STARTS, json.dumps(sys.path), str(folder)], capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr[-2000:]
    return json.loads(done.stdout.splitlines()[-1])


def test_our_newest_stays_although_another_program_has_it_all_the_while(tmp_path, me):
    """With the right to delete it, and every sharing: the look's open passes and CPython's does not. Opened again to be judged,
    our newest had been called old, and another account's older one came into force."""
    import calibrations
    from edubotics_robot import kit_state

    folder, other = folder_of(tmp_path, me, me), folder_of(tmp_path, f"{me}.2", me)
    old, newest = calibrations.an_arm_check("2040-01-01T00:00:00Z"), calibrations.an_arm_check("2020-01-01T00:00:00Z")
    from physical_ai_server.workflow.autocal import store

    store.Store(str(other)).write(old)
    kit_state.Account(folder, calibrations.V1).choose()
    ours = store.Store(str(folder))
    ours.write(newest)
    inside = folder / kit_calib.CALIBRATION
    with another_program(inside, "arm_check.json", 0x00010000 | 0x80000000, 7) as child:
        assert child.stdout.readline().split() == ["held", "arm_check.json"]
        with pytest.raises(PermissionError):
            open(ours.path, "rb").close()
        for _ in range(2):
            word, *store_says = a_start(folder)
            assert (word["present"], word["code"], word["created_utc"]) == (True, "own", newest["created_utc"])
            assert store_says == ["ok", "none", newest["created_utc"]], "the node works with it although it cannot open it"
    assert sorted(os.listdir(inside)) == ["arm_check.json", "seen.json"]
    assert kit_state.Account(folder, calibrations.V1).choose()["created_utc"] == newest["created_utc"]


def test_an_old_arm_check_that_cannot_be_moved_counts_no_more(tmp_path, me):
    """Somebody has skipped the arm check since, for the whole kit. A program has ours open and shares no deletion."""
    import calibrations
    from edubotics_robot import kit_state
    from physical_ai_server.workflow.autocal import store

    folder, other = folder_of(tmp_path, me, me), folder_of(tmp_path, f"{me}.2", me)
    old, newest = calibrations.an_arm_check("2040-01-01T00:00:00Z"), calibrations.a_skip_s_record("2020-01-01T00:00:00Z")
    store.Store(str(folder)).write(old)
    kit_state.Account(other, calibrations.V1).choose()
    store.Store(str(other)).write_camera_only(newest)
    store.Store(str(other)).retire_arm_check()
    inside = folder / kit_calib.CALIBRATION
    with another_program(inside, "arm_check.json", 0x80000000, 3) as child:
        assert child.stdout.readline().split() == ["held", "arm_check.json"]
        word, *store_says = a_start(folder)
        assert (word["present"], word["kind"], word["folder"]) == (True, "camera_only", f"{me}.2")
        assert store_says == ["none", "ok", newest["created_utc"]] and "arm_check.json" in os.listdir(inside)
    word, *store_says = a_start(folder)
    assert store_says == ["none", "ok", newest["created_utc"]] and "arm_check.json" not in os.listdir(inside)
    assert [name for name in os.listdir(inside) if name.startswith("arm_check.superseded-")]


def test_an_arm_check_that_was_told_to_have_failed_counts_for_nobody(tmp_path, me):
    """A scanner has the new file, without sharing its deletion: the store can neither place it nor take it away."""
    import calibrations
    from edubotics_robot import kit_state

    folder, other = folder_of(tmp_path, me, me), folder_of(tmp_path, f"{me}.2", me)
    first, failed = calibrations.an_arm_check("2020-01-01T00:00:00Z"), calibrations.an_arm_check("2040-01-01T00:00:00Z")
    from physical_ai_server.utils import platform_compat
    from physical_ai_server.workflow.autocal import store

    ours, inside = store.Store(str(folder)), folder / kit_calib.CALIBRATION
    ours.write(first)
    kit_state.Account(folder, calibrations.V1).choose()
    with another_program(inside, ".arm_check.json.*.tmp", 0x80000000, 1) as child:
        with open(ours.path, "rb"), platform_compat.patience(10), pytest.raises(PermissionError):      # until the scanner has it
            ours.write(failed)
        assert child.stdout.readline().startswith("held .arm_check.json.")
        left = os.listdir(inside)
        (tmp,) = [name for name in left if name.endswith(".tmp")]
        assert kit_calib.void_name(tmp, (inside / tmp).read_bytes()) in left
        for one in (other, folder):
            word = kit_state.Account(one, calibrations.V1).choose()
            assert (word["present"], word["created_utc"]) == (True, first["created_utc"])
    assert kit_state.Account(folder, calibrations.V1).choose()["created_utc"] == first["created_utc"]
    assert sorted(os.listdir(inside)) == ["arm_check.json", "seen.json"]


def test_the_names_of_accounts_by_windows_own_words(me, record_property):
    name_of = kit_calib.SYSTEM.name_of
    assert name_of(me).lower() == os.environ["EDUBOTICS_PROOF_USER"].lower()
    assert name_of(kit_calib.ADMINISTRATORS) and name_of("S-1-5-21-1-2-3-4567") is None and name_of("x") is None
    began = time.monotonic()
    name_of("S-1-12-1-111111111-2222222222-3333333333-444444444")
    record_property("an_unknown_entra_account_s", round(time.monotonic() - began, 3))


def test_three_hundred_accounts(tmp_path, me, record_property):
    """Left-over folders of last years' classes. All are this account's here, by number: the owner in the name is what the
    survey compares, so each but nine is judged and passed over; so the reading is timed over one folder three hundred times."""
    marks: list = []
    folder = folder_of(tmp_path, me, me)
    for number in range(300):
        marks.append(f"{number:064x}")
    put(folder, "2030-01-01T00:00:00Z", seen=marks)
    for number in range(300):
        name = f"{me.rpartition('-')[0]}-{70000 + number}"
        kit_calib.SYSTEM.make_folder(tmp_path / "calib" / name, f"O:{me}" + kit_calib.PRIVATE_SDDL.format(sid=me))
    began = time.monotonic()
    found = kit_calib.survey(tmp_path / "calib")
    survey_s = time.monotonic() - began
    began = time.monotonic()
    for _ in range(300):
        kit_calib.within(5.0, lambda: kit_calib._folder(folder))
    read_s = time.monotonic() - began
    record_property("300_folders_judged_s", round(survey_s, 3))
    record_property("300_folders_read_s", round(read_s, 3))
    assert [record.folder for record in found.records] == [me]
    assert survey_s + read_s < kit_calib.ALL_S / 2
