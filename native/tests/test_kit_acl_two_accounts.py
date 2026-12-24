# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Two real accounts of one Windows PC and the robot they share (spec C, C4-08a acceptance 7b; owner R17).

``prepare_windows_leg.ps1`` ran ``tools/kit_acl_probe.py`` as the administrator with two local standard users and wrote
what each action came to into the leg's evidence. ``wrong_in`` says what has to stand there; everywhere else it judges a run
of the same probe on a disk that forbids nothing, so it is known to see an open kit. The school's own account types (a
domain's, Entra's) are ``SCHOOL-PC``'s.
"""

from __future__ import annotations

import contextlib
import ctypes
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))
sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import fake_dll  # noqa: E402
import fake_ntfs  # noqa: E402
import kit_acl_probe  # noqa: E402
from edubotics_proc import identity, kit_calib, sandbox  # noqa: E402
from edubotics_runtime.logger import SINK  # noqa: E402
from edubotics_station import kit_state, policy, ports, robot_env, texts_de  # noqa: E402

ALLOWED = {"A sets the wrist camera", "A takes the robot and lets go", "B reads A's arm check", "B sets the tower's profile",
           "B takes the robot and lets go", "B writes in its own folder", "B overwrites what kit.json says",
           "A sets the wrist camera after it", "A sets the wrist camera in the new one",
           "A takes the robot after it", "B reads A's arm check after the repair", "B holds A's folder while it looks"}
DENIED = {"B makes a file in A's folder", "B makes a file beside A's arm check", "B overwrites A's arm check",
          "B renames A's arm check", "B deletes A's arm check", "B renames A's folder", "B deletes A's folder",
          "B opens A's folder to everybody", "B takes A's folder", "B makes a file in calib", "B makes a folder in the kit",
          "B renames calib", "B renames the kit", "B renames the folder above the kit", "B opens the kit to everybody",
          "B moves a file into the kit", "B makes a file in the kit", "B overwrites A's arm check after the repair",
          "B writes in A's list", "B replaces A's list",
          *(what.format(name) for name in ("owner.lock", "kit.json") for what in (
              "B deletes {}", "B renames {}", "B replaces {} with one made elsewhere", "B shuts the others out of {}",
              "B marks {} read-only"))}


def expected(a: str, b: str) -> dict:
    """What has to be so afterwards; ``None`` is what a step without an answer leaves when nothing stopped it."""
    installer = kit_calib.ADMINISTRATORS
    return {
        "B is first": True, "squatted owner": b, "the installer": None, "owners": [installer] * 5, "forged is gone": True,
        "the installer again": None, "A's folder": True, "A's arm check is made": True, "A judges its folder": "ok",
        "A judges its arm check": "ok", "what B reads": [0, "legacy", True], "what B set": [0, "tower_v1", True],
        "B's folder": True, "B judges both": ["ok", "ok"], "B makes a file of its own": True,
        "B takes the next name of A's folder": None, "owners of the two": [a, b], "the squatted name": "owner_mismatch",
        "A's arm check": "A's", "A after B's writing": [0, "legacy", False], "what is kept": [0, "legacy", True],
        "B makes an old kit": True, "files of a user in their place": [installer] * 2, "a new kit after it": [0, "legacy", False],
        "a folder and a junction in their place": [True, True, "A's"], "B shuts a folder": True,
        "the installer over it": [installer] * 5, "A opens its folder": None, "A's folder once A opened it": "dacl",
        "repaired": [True, "ok"], "an elevated first start": [True, "ok"],
        "A measures": True, "a junction for the folder inside": True, "a junction for the folder": True,
        "a symbolic link for the file": True, "a second name of the file": True, "what all of that brings B": [a],
        "what all of that brings A": [a], "what B's own files there bring": [a, b + ".2", b + ".4", b + ".5"],
        "A's is still there": True, "B measures after A": True,
        "the newest for B": [b, a], "the newest for A": [b, a], "B knows A's name": True, "B shuts its own calibration": None,
        "what A sees of a shut one": [a, "unread: " + b], "whose an elevated app's file is": installer}


# Nothing depends on these answers: why ``Windows.move`` is there; what Windows refuses a standard user of its own accord.
LOOKED_AT = {"it is moved by its name", "B may link the file itself", "B may give the file a second name"}


def wrong_in(said: dict, a: str, b: str) -> list:
    """What differs from the kit owner R17 decided, each with what came instead. An answer that is missing is wrong too."""
    results, notes = said["results"], said["notes"]
    wrong = ["the probe ended early: " + said["ended early"]] if "ended early" in said else []
    wrong += [f"{name}: {results.get(name, 'no answer')}, not {word}" for names, word in ((ALLOWED, "done"), (DENIED, "denied"))
              for name in sorted(names) if results.get(name) != word]
    wrong += [f"{name}: {notes.get(name, 'no answer')}, not {value}" for name, value in expected(a, b).items()
              if name not in notes or notes[name] != value]
    return wrong + [f"{name}: nobody asked for it" for name in sorted(
        set(results) ^ set(results) & (ALLOWED | DENIED) | set(notes) - set(expected(a, b)) - LOOKED_AT)]


@pytest.mark.windows
def test_what_two_accounts_can_do_to_each_other(record_property):
    evidence = json.loads(Path(os.environ["EDUBOTICS_WINDOWS_LEG_EVIDENCE"]).read_text("utf-8-sig"))
    said = evidence["kit_probe"]
    assert "error" not in said, said
    record_property("moved_by_name", said["said"]["notes"].get("it is moved by its name"))
    wrong = wrong_in(said["said"], said["accounts"][0], said["accounts"][1])
    assert wrong == [], "\n".join([*wrong, "the kit's own log:", *said["said"]["log"]])


@pytest.fixture
def probed(tmp_path, monkeypatch, capsys):
    """The whole probe as its command runs, on a disk that knows owners and lists and forbids nothing: ``run()`` is what it
    prints."""
    disk = fake_ntfs.Security(kit_calib.ADMINISTRATORS)
    monkeypatch.setattr(kit_calib, "SYSTEM", disk)
    monkeypatch.setattr(kit_calib, "within", kit_calib.within)                              # put back afterwards
    accounts, logons = {"a": fake_ntfs.A, "b": fake_ntfs.B}, []
    disk.names = {sid: name for name, sid in accounts.items()}

    @contextlib.contextmanager
    def as_user(name, password):
        logons.append(name)
        if len(logons) == run.refuse_logon:
            raise OSError(1326, "the logon failed")
        assert password == f"password of {name}"
        disk.account = accounts[name]
        try:
            yield
        finally:
            disk.account = kit_calib.ADMINISTRATORS
    monkeypatch.setattr(kit_acl_probe, "as_user", as_user)
    # an action that Windows denies has no effect there; here none of a user's has one, so that the next one finds its file
    for name in ("rename", "replace", "unlink"):
        real = getattr(os, name)
        monkeypatch.setattr(kit_acl_probe.os, name, lambda old, *new, real=real: os.stat(old) and None if disk.account
                            != kit_calib.ADMINISTRATORS else real(old, *new))
    chmod, mkdir, second_name = os.chmod, os.mkdir, os.link

    def link(path, new):
        second_name(path, new)
        disk.facts_of[os.path.abspath(new)] = disk.facts(path)                              # one file, whatever it is called

    def marked(path, mode):
        if disk.account not in (kit_calib.ADMINISTRATORS, disk.facts(path).owner):
            raise PermissionError(5, "Access is denied")
        chmod(path, mode)

    def made(path, *mode):
        mkdir(path, *mode)
        disk.change(path)                                                                   # whose it is from now on
    monkeypatch.setattr(kit_acl_probe.os, "link", link)
    monkeypatch.setattr(kit_acl_probe.os, "chmod", marked)
    monkeypatch.setattr(kit_acl_probe.os, "mkdir", made)
    monkeypatch.setattr(kit_acl_probe.shutil, "rmtree", lambda path, *how, **more: None)
    monkeypatch.setattr(ports, "user_sid", lambda: "S-1-5-21-1111111111-222222222-333333333-500")
    monkeypatch.setattr(SINK, "emit", SINK.emit)                                            # put back afterwards

    def run() -> dict:
        given = [line for name in "ab" for line in (name, accounts[name], f"password of {name}")]
        monkeypatch.setattr(sys, "stdin", io.StringIO("\ufeff" + "\r\n".join(given) + "\r\n"))
        monkeypatch.setattr(sys, "argv", ["kit_acl_probe.py", str(tmp_path / "Probe")])
        assert kit_acl_probe.main() == 0
        return json.loads(capsys.readouterr().out)
    run.refuse_logon, run.disk = 0, disk
    return run


# What this disk cannot answer as Windows does: it lets B write where it may not, and deletes nothing for a user.
ONLY_WINDOWS = {"A's arm check", "a folder and a junction in their place", "what A sees of a shut one",
                "whose an elevated app's file is", "what B's own files there bring"}


@pytest.mark.depsfree
@pytest.mark.skipif(sys.platform == "win32", reason="there the administrator runs the probe, with two real accounts")
def test_the_probe_runs_to_its_end_and_an_open_kit_is_seen(probed):
    """Every action it names is ``done``, and the judgement calls each one that Windows has to deny. Every fact this disk can
    answer is as it has to be: with only the actions asked for, a step that had slid into an ``except`` was not missed."""
    said = probed()
    assert set(said["results"]) == ALLOWED | DENIED and "ended early" not in said
    assert set(said["notes"]) == set(expected("", "")) | LOOKED_AT
    wrong = {line.partition(": ")[0]: line for line in wrong_in(said, fake_ntfs.A, fake_ntfs.B)}
    assert set(wrong) - DENIED == ONLY_WINDOWS, wrong
    assert {name for name in DENIED if said["results"][name] == "done"} <= set(wrong) and len(set(wrong) & DENIED) > 20


@pytest.mark.depsfree
@pytest.mark.skipif(sys.platform == "win32", reason="there the administrator runs the probe, with two real accounts")
def test_one_step_that_fails_costs_the_probe_that_one_step(probed, monkeypatch):
    """37 answers were lost behind one error, and with them the proof of a whole run."""
    make_file, moved = probed.disk.make_file, probed.disk.move

    def breaks(path, sddl):
        if Path(path).name == "made elsewhere":
            raise RuntimeError("planted")
        return make_file(path, sddl)

    def refused(old, new):
        if "-shut" in str(old):
            raise PermissionError(5, "Access is denied")
        moved(old, new)
    monkeypatch.setattr(probed.disk, "make_file", breaks)
    monkeypatch.setattr(probed.disk, "move", refused)
    said = probed()
    assert set(said["results"]) == ALLOWED | DENIED and set(said["notes"]) == set(expected("", "")) | LOOKED_AT
    wrong = wrong_in(said, fake_ntfs.A, fake_ntfs.B)
    assert "B makes a file of its own: failed: RuntimeError: planted, not True" in wrong
    assert [line for line in wrong if line.startswith("the installer over it: failed: InTheWay")]
    assert said["notes"]["repaired"] == [True, "ok"], "and what comes after it is there"


@pytest.mark.depsfree
@pytest.mark.skipif(sys.platform == "win32", reason="there the administrator runs the probe, with two real accounts")
def test_a_probe_that_ends_early_says_what_it_has_and_what_is_missing(probed):
    probed.refuse_logon = 5
    said = probed()
    wrong = wrong_in(said, fake_ntfs.A, fake_ntfs.B)
    assert "the probe ended early: OSError: [Errno 1326] the logon failed" == wrong[0]
    assert said["results"]["A sets the wrist camera"] == "done" and said["notes"]["owners of the two"] == [fake_ntfs.A, fake_ntfs.B]
    assert "A sets the wrist camera after it: no answer, not done" in wrong and "repaired: no answer, not [True, 'ok']" in wrong


class Logon(fake_dll.FakeDll):
    """The five calls of ``as_user``: a PC that grants no network logon, only an interactive one."""

    def __init__(self) -> None:
        self.calls: list = []

    def do_LogonUserW(self, name, domain, password, kind, provider, token):
        self.calls.append((name, domain, password, kind, provider))
        self.last_error = 1385                             # ERROR_LOGON_TYPE_NOT_GRANTED
        if kind != 2 or password != "geheim":
            return 0
        token[0] = 0x7FFB_0000_4321
        return 1

    def do_ImpersonateLoggedOnUser(self, token):
        self.calls.append(("impersonate", token))
        return 1

    def do_RevertToSelf(self):
        self.calls.append("revert")
        return 1

    def do_CloseHandle(self, handle):
        self.calls.append(("close", handle))
        return 1


@pytest.mark.depsfree
def test_the_probe_acts_as_the_other_account_and_comes_back(monkeypatch):
    dll = Logon().install(monkeypatch)
    with pytest.raises(ZeroDivisionError):
        with kit_acl_probe.as_user("a", "geheim"):
            assert dll.calls[-1] == ("impersonate", 0x7FFB_0000_4321)
            1 / 0
    assert dll.calls == [("a", ".", "geheim", 3, 0), ("a", ".", "geheim", 2, 0), ("impersonate", 0x7FFB_0000_4321), "revert",
                         ("close", 0x7FFB_0000_4321)]
    with pytest.raises(OSError):
        with kit_acl_probe.as_user("a", "falsch"):
            pytest.fail("as nobody else")


# ── Windows' own calls, as the standard user of the leg ──────────────────────────────────────────────────────

@pytest.mark.windows
def test_the_real_windows_says_who_owns_a_folder(tmp_path):
    """A folder of its own, one of Windows', a loosened list that is repaired, a junction."""
    me, system = ports.user_sid(), kit_calib.SYSTEM
    own = tmp_path / "calib" / me
    own.parent.mkdir()
    assert kit_calib.ensure_own_folder(tmp_path, me, True) == own and not system.make_folder(own, f"O:{me}")
    facts = system.facts(own)
    assert facts.folder and not facts.reparse and facts.owner == me and facts.dacl
    assert system.facts(os.environ["SystemRoot"]).owner not in (me, None)
    subprocess.run(["icacls", str(own), "/grant", "*S-1-5-32-545:(OI)(CI)M"], check=True, capture_output=True)
    assert kit_calib.folder_verdict(own) == "dacl" and "S-1-5-32-545 may 0x1301bf" in kit_calib.described(own)
    assert kit_calib.ensure_own_folder(tmp_path, me, True) == own and system.facts(own) == facts, "what icacls added is gone"
    junction = tmp_path / "junction"
    subprocess.run(["cmd", "/c", "mklink", "/J", str(junction), str(own)], check=True, capture_output=True)
    assert system.facts(junction).reparse and not system.facts(own).reparse


@pytest.mark.windows
@pytest.mark.parametrize("above", ["this account's %LOCALAPPDATA%", "Python's mode 0o700", "a school's image"])
def test_the_folder_of_a_real_account_under_whatever_lies_above(tmp_path, above, record_property):
    """The install of one account: the kit lies in the profile, below the entries Windows, Python and an image put there
    (the first run on GitHub's machine was refused below Python's own). Each list is written into the leg's record."""
    me = ports.user_sid()
    with contextlib.ExitStack() as after:
        if above.startswith("this"):
            top = Path(tempfile.mkdtemp(prefix="EduBoticsProbe", dir=os.environ["LOCALAPPDATA"]))
            after.callback(shutil.rmtree, top, True)
            root = top / "plain"                                    # not mkdtemp's own folder: that one has Python's list
            subprocess.run(["icacls", str(top), "/reset"], check=True, capture_output=True)
        else:
            root = tmp_path / "profile"
            root.mkdir(mode=0o700 if above.startswith("Python") else 0o777)
            if above.startswith("a school"):
                subprocess.run(["icacls", str(root), "/grant", "*S-1-5-32-545:(OI)(CI)M", "*S-1-3-1:(OI)(CI)(IO)F"],
                               check=True, capture_output=True)
        (root / "kit" / "calib").mkdir(parents=True)
        own = kit_calib.ensure_own_folder(root / "kit", me, False)
        for name, path in (("above", root.parent if above.startswith("this") else root), ("calib", own.parent), ("own", own)):
            record_property(name, kit_calib.described(path))
        assert own.name == me and kit_calib.folder_verdict(own) == "ok" and os.listdir(own.parent) == [me]
        assert {ace.sid for ace in kit_calib.SYSTEM.facts(own).dacl} == {me, kit_calib.ADMINISTRATORS, kit_calib.LOCAL_SYSTEM}
        (own / "calibration").mkdir()
        (own / "calibration" / "arm_check.json").write_text("{}")
        inside = kit_calib.SYSTEM.facts(own / "calibration" / "arm_check.json")
        assert inside.owner == me and {ace.sid for ace in inside.dacl} == {me, kit_calib.ADMINISTRATORS, kit_calib.LOCAL_SYSTEM}


@pytest.mark.windows
def test_a_private_folder_on_the_real_disk(tmp_path):
    me, path = ports.user_sid(), tmp_path / "Daten" / "ich"
    assert kit_calib.ensure_private_folder(path, me) and kit_calib.ensure_private_folder(path, me)
    assert {ace.sid for ace in kit_calib.SYSTEM.facts(path).dacl} == {me, kit_calib.ADMINISTRATORS, kit_calib.LOCAL_SYSTEM}
    (path / "x").write_text("x")
    subprocess.run(["icacls", str(path), "/grant", "*S-1-5-32-545:(OI)(CI)M"], check=True, capture_output=True)
    assert kit_calib.ensure_private_folder(path, me) and (path / "x").read_text() == "x"
    assert "S-1-5-32-545" not in {ace.sid for ace in kit_calib.SYSTEM.facts(path).dacl}
    assert not kit_calib.ensure_private_folder(Path(os.environ["SystemRoot"], "EduBotics"), me)


@pytest.mark.windows
def test_the_lock_of_the_robot_on_the_real_disk(tmp_path):
    """Shared for reading only: the second one cannot have it and can read whose it is; nobody can delete it meanwhile."""
    first = kit_state.KitState(tmp_path / "kit", False, policy.Account("S-1-5-21-1-2", "max"))
    second = kit_state.KitState(tmp_path / "kit", False, policy.Account("S-1-5-21-3-4", "eva"))
    assert first.take("environment") is None
    assert second.take("environment") == texts_de.KIT_IN_USE_DE.format(name="max") and second.holder() == "max"
    with pytest.raises(PermissionError):
        os.unlink(tmp_path / "kit" / "owner.lock")
    first.release()
    assert second.take("environment") is None and second.holder() == "eva"
    second.release()


@pytest.mark.windows
def test_this_process_and_its_account_by_windows_own_words():
    said = identity.of(os.getpid())
    assert os.path.samefile(said["image"], sys.executable)
    import time

    made = said["created"] / 1e7 - 11_644_473_600                                    # 1601 to 1970, in seconds
    assert time.time() - 7200 < made < time.time()
    assert identity.of(os.getppid())["pid"] == os.getppid()
    assert ports.account_name().lower() == os.environ["EDUBOTICS_PROOF_USER"].lower()
    with pytest.raises(OSError):
        identity.of(4)                                                               # System: not this account's to ask


@pytest.mark.windows
def test_the_real_windows_makes_no_file_where_something_stands_and_moves_it_aside(tmp_path, record_property):
    """The installer's two calls, by the product's own ``Windows``: the number for a folder, a junction and a file in the
    file's place, each of them „something is there“; and the new name, which a junction gets itself. What only an
    administrator may move is the probe's."""
    system, sddl, target = kit_calib.SYSTEM, "D:P(A;;FA;;;WD)", tmp_path / "target"
    target.mkdir()
    (target / "inside").write_text("untouched")
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateFileW.restype = ctypes.c_void_p
    for what, make in {"a folder": Path.mkdir, "a junction": lambda path: kit_acl_probe.linked(path, target),
                       "a file": lambda path: path.write_text("old")}.items():
        path = tmp_path / what
        make(path)
        kernel32.CreateFileW(str(path), 0x40000000, 7, None, 1, 0x80, None)                          # CREATE_NEW
        record_property(what.replace(" ", "_"), ctypes.get_last_error())
        assert system.make_file(path, sddl) is False, what
        facts, new = system.facts(path), tmp_path / f"{what} — bei Seite ä"
        system.move(path, new)
        assert not os.path.lexists(path) and system.facts(new) == facts, what
        assert system.make_file(path, sddl) is True and not system.facts(path).folder, what
    assert (target / "inside").read_text() == "untouched"
    with pytest.raises(OSError):
        system.make_file(tmp_path / "nowhere" / "x", sddl)
    with pytest.raises(OSError):
        system.move(tmp_path / "nowhere", tmp_path / "x")


@pytest.mark.windows
def test_a_process_ends_while_a_thread_of_it_hangs_in_the_loader():
    """A driver's DLL that never comes back holds the lock ExitProcess waits for, and ``os._exit`` is ExitProcess: the last
    resort of a station would stand there with the arm under power."""
    code = """
import ctypes, sys, threading, time
sys.path.insert(0, sys.argv[1])
from edubotics_proc import log_drain
held = threading.Event()
def hang():
    if ctypes.WinDLL("ntdll").LdrLockLoaderLock(0, None, ctypes.byref(ctypes.c_void_p())) == 0:
        held.set()
    time.sleep(1000)
threading.Thread(target=hang, daemon=True).start()
log_drain.end_now(7 if held.wait(10) else 8)
"""
    process = subprocess.Popen([sys.executable, "-X", "utf8", "-c", code, str(Path(__file__).resolve().parents[1] / "engine")])
    try:
        assert process.wait(30) == 7
    finally:
        process.kill()


@pytest.mark.windows
def test_the_disk_and_the_container_by_windows_own_words(tmp_path):
    assert policy.volume_of(tmp_path / "not" / "there") == policy.Volume(policy.FIXED, "NTFS", False)
    assert policy.volume_of(Path("Q:\\nowhere")).kind == 1
    assert policy.registry_values() == {}
    userenv, advapi32 = ctypes.WinDLL("userenv"), ctypes.WinDLL("advapi32")
    sid, text = ctypes.c_void_p(), ctypes.c_wchar_p()
    advapi32.ConvertSidToStringSidW.argtypes = (ctypes.c_void_p, ctypes.POINTER(ctypes.c_wchar_p))
    assert userenv.DeriveAppContainerSidFromAppContainerName(sandbox.CONTAINER_NAME, ctypes.byref(sid)) == 0
    assert advapi32.ConvertSidToStringSidW(sid, ctypes.byref(text))
    assert text.value == sandbox.package_sid()


@pytest.mark.windows
def test_the_longest_path_windows_opens():
    """``robot_env.PATH_MAX``, and ``policy.long_paths`` against what this very Windows does."""
    with tempfile.TemporaryDirectory(prefix="p") as folder:
        below = os.path.join(folder, "d" * 100)
        os.mkdir(below)
        for length, opens in ((robot_env.PATH_MAX, True), (robot_env.PATH_MAX + 1, policy.long_paths())):
            path = os.path.join(below, "x" * (length - len(below) - 1))
            try:
                with open(path, "w"):
                    opened = True
            except OSError:
                opened = False
            assert len(path) == length and opened is opens, (length, opens)
