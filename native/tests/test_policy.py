# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What the school's IT and the kind of install decide (spec C, C4-08a acceptance 8; Appendix 4 B6)."""

from __future__ import annotations

import ast
import collections
import ctypes
from pathlib import Path, PureWindowsPath
import random
import sys

import pytest

ENGINE = Path(__file__).resolve().parents[1] / "engine"
sys.path.insert(0, str(ENGINE))
sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import fake_dll  # noqa: E402
import fake_ntfs  # noqa: E402
import hostile  # noqa: E402
from edubotics_proc import kit_calib  # noqa: E402
from edubotics_station import policy, texts_de  # noqa: E402

pytestmark = pytest.mark.depsfree
ACCOUNT = policy.Account(fake_ntfs.A, "schüler.max")
LOCAL = r"C:\Users\max\AppData\Local"
ENVIRON = {"LOCALAPPDATA": LOCAL, "ProgramFiles": r"C:\Program Files", "ProgramFiles(x86)": r"C:\Program Files (x86)",
           "ProgramData": r"C:\ProgramData"}
MACHINE_APP, USER_APP = r"C:\Program Files\EduBotics Station\app-3.1.0", LOCAL + r"\Programs\EduBotics Station\app-3.1.0"
NTFS = policy.Volume(policy.FIXED, "NTFS", False)


@pytest.fixture(autouse=True)
def private(monkeypatch):
    """The folder a ``DataRoot`` names, made or found: what the access lists say is ``test_kit_calib_folders``' business."""
    asked = []
    monkeypatch.setattr(kit_calib, "ensure_private_folder", lambda path, sid: asked.append((str(path), sid)) or True)
    return asked


def read(app=USER_APP, volume=NTFS, **keys) -> policy.Policy:
    return policy.read(app, ENVIRON, ACCOUNT, registry=lambda: keys, volume=lambda path: volume, paths=PureWindowsPath)


def test_without_a_policy_an_account_has_its_folder_under_localappdata(private):
    assert read() == policy.Policy(for_machine=False, lan_mode=False, update_mode="self",
                                   user_root=PureWindowsPath(LOCAL, "EduBoticsStation"),
                                   webview=PureWindowsPath(LOCAL, "EduBoticsStation", "webview"),
                                   kit_root=PureWindowsPath(LOCAL, "EduBoticsStation", "kit"))
    assert private == [], "the profile's own access list keeps the others out"


def test_an_install_for_the_whole_pc_shares_the_kit_and_is_the_it_s_to_update():
    machine = read(app=MACHINE_APP)
    assert machine.for_machine and machine.kit_root == PureWindowsPath(r"C:\ProgramData\EduBoticsStation\kit")
    assert machine.update_mode == "managed", "also with the key absent"
    assert read(app=MACHINE_APP, UpdateMode="self").update_mode == "managed"
    assert machine.user_root == read().user_root
    assert read(app=r"c:\PROGRAM FILES (X86)\EduBotics Station").for_machine
    assert not read(app=r"C:\Program Files Extra\EduBotics").for_machine


@pytest.mark.parametrize("value, mode", [("self", "self"), ("managed", "managed"), ("Managed", "managed"),
                                         ("manged", "managed"), (0, "managed"), (None, "self"), ("", "self")])
def test_a_word_nobody_knows_is_the_it_s_wish_not_to_have_updates(value, mode):
    assert read(**({} if value is None else {"UpdateMode": value})).update_mode == mode


@pytest.mark.parametrize("value, on", [(1, True), (0, False), (2, False), ("1", False), (b"\x01", False), (None, False)])
def test_the_ipad_s_way_in_is_open_for_exactly_one_value(value, on):
    assert read(**({} if value is None else {"LanMode": value})).lan_mode is on


@pytest.mark.parametrize("template, root", [
    (r"D:\EduBotics\%USERNAME%", r"D:\EduBotics\schüler.max"), (r"D:\Daten\%USERSID%\EduBotics", f"D:\\Daten\\{fake_ntfs.A}\\EduBotics"),
    (r"d:/daten/%username%/", r"D:\daten\schüler.max"), ("  D:\\x\\%USERNAME%  ", r"D:\x\schüler.max")])
def test_a_data_root_of_the_it_s_choice(private, template, root):
    found = read(DataRoot=template)
    assert found.user_root == PureWindowsPath(root) and private == [(str(found.user_root), fake_ntfs.A)]
    assert found.webview == PureWindowsPath(LOCAL, "EduBoticsStation", "webview"), "the cloud login never leaves the profile"
    assert found.kit_root == PureWindowsPath(LOCAL, "EduBoticsStation", "kit")


REFUSED = {
    "no part of the account": (r"D:\EduBotics", NTFS, texts_de.DATA_ROOT_SHARED_DE),
    "a variable nobody expands": (r"D:\%USERNAME%\%CLASS%", NTFS, texts_de.DATA_ROOT_NO_PATH_DE),
    "a relative path": (r"EduBotics\%USERNAME%", NTFS, texts_de.DATA_ROOT_NO_PATH_DE),
    "a drive without a root": (r"D:EduBotics\%USERNAME%", NTFS, texts_de.DATA_ROOT_NO_PATH_DE),
    "a way back up": (r"D:\%USERNAME%\..\all", NTFS, texts_de.DATA_ROOT_NO_PATH_DE),
    "a number": (7, NTFS, texts_de.DATA_ROOT_NO_PATH_DE),
    "a share": (r"\\server\daten\%USERNAME%", NTFS, texts_de.DATA_ROOT_DISK_DE),
    "a device path": (r"\\?\UNC\server\daten\%USERNAME%", NTFS, texts_de.DATA_ROOT_DISK_DE),
    "a network drive": (r"H:\%USERNAME%", policy.Volume(4, "NTFS", False), texts_de.DATA_ROOT_DISK_DE),
    "a stick": (r"E:\%USERNAME%", policy.Volume(2, "NTFS", False), texts_de.DATA_ROOT_DISK_DE),
    "no such drive": (r"Q:\%USERNAME%", policy.Volume(1, "", False), texts_de.DATA_ROOT_DISK_DE),
    "exFAT": (r"D:\%USERNAME%", policy.Volume(policy.FIXED, "exFAT", False), texts_de.DATA_ROOT_DISK_DE),
    "ReFS": (r"D:\%USERNAME%", policy.Volume(policy.FIXED, "ReFS", False), texts_de.DATA_ROOT_DISK_DE),
    "a synced folder": (r"C:\Users\%USERNAME%\OneDrive\EduBotics", policy.Volume(policy.FIXED, "NTFS", True),
                        texts_de.DATA_ROOT_SYNCED_DE),
    "the old product's folder": (LOCAL + r"\EduBotics\%USERNAME%", NTFS, texts_de.DATA_ROOT_OTHER_PRODUCT_DE),
    "the old product's folder in other letters": (LOCAL.upper() + r"\EDUBOTICS\%USERNAME%", NTFS,
                                                  texts_de.DATA_ROOT_OTHER_PRODUCT_DE),
    "the old product's machine folder": (r"C:\ProgramData\EduBotics\%USERNAME%", NTFS, texts_de.DATA_ROOT_OTHER_PRODUCT_DE),
    "the old product's install": (r"C:\Program Files\EduBotics\%USERNAME%", NTFS, texts_de.DATA_ROOT_OTHER_PRODUCT_DE),
}


@pytest.mark.parametrize("template, volume, sentence", REFUSED.values(), ids=REFUSED)
def test_a_data_root_that_would_lose_or_mix_data_is_refused_in_german(template, volume, sentence):
    with pytest.raises(policy.Refused) as refusal:
        read(DataRoot=template, volume=volume)
    assert str(refusal.value) == sentence.format(path=template) and str(template) in str(refusal.value)


def test_a_folder_beside_the_old_product_s_is_fine():
    assert read(DataRoot=LOCAL + r"\EduBotics2\%USERNAME%").user_root.name == "schüler.max"


def test_a_data_root_others_can_write_in_is_refused(monkeypatch):
    """Under ``D:\\`` every account may change what lies there by default: a forged robot key would get the student's
    token, and a folder another account made first is that account's."""
    monkeypatch.setattr(kit_calib, "ensure_private_folder", lambda path, sid: False)
    with pytest.raises(policy.Refused) as refusal:
        read(DataRoot=r"D:\EduBotics\%USERNAME%")
    assert str(refusal.value) == texts_de.DATA_ROOT_NOT_PRIVATE_DE.format(path=r"D:\EduBotics\schüler.max")
    assert refusal.value.why.startswith(r"D:\EduBotics\schüler.max: "), "for the log: who may write there"


def test_a_data_root_is_the_way_out_of_a_long_profile_name():
    """A domain's account whose folder name lets no recording fit under ``%LOCALAPPDATA%`` (``robot_env.ROOT_MAX``)."""
    from edubotics_station import robot_env

    profile = "vorname.nachname1234.OSTSCHULZENTRUM.000"
    environ = {**ENVIRON, "LOCALAPPDATA": rf"C:\Users\{profile}\AppData\Local"}
    account = policy.Account(fake_ntfs.A, "vorname.nachname1234")

    def root(**keys) -> str:
        return str(policy.read(USER_APP, environ, account, registry=lambda: keys, volume=lambda path: NTFS,
                               paths=PureWindowsPath).user_root)
    assert len(root()) > robot_env.ROOT_MAX
    for template in (r"D:\EduBotics\%USERNAME%", r"D:\EduBotics\%USERSID%"):
        assert len(root(DataRoot=template)) <= robot_env.ROOT_MAX


@pytest.mark.parametrize("value, on", [(1, True), (0, False), (None, False), ("closed", False)])
def test_whether_an_administrator_switched_long_paths_on(monkeypatch, value, on):
    """The switch Windows documents (LongPathsEnabled); ``python.exe`` asks for it in its own manifest."""
    import contextlib
    import types

    def open_key(root, path):
        assert (root, path) == ("HKLM", r"SYSTEM\CurrentControlSet\Control\FileSystem")
        if value == "closed":
            raise PermissionError(5, "no")
        return contextlib.nullcontext("key")

    def query(key, name):
        assert (key, name) == ("key", "LongPathsEnabled")
        if value is None:
            raise FileNotFoundError(2, "no value")
        return value, 4
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setitem(sys.modules, "winreg", types.SimpleNamespace(
        HKEY_LOCAL_MACHINE="HKLM", OpenKey=open_key, QueryValueEx=query))
    assert policy.long_paths() is on


def test_the_registry_is_asked_for_exactly_the_policy(monkeypatch):
    """Windows' own module in Python: the 64-bit view, read access, a value that is not there."""
    import types

    opened = []

    class Key:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            opened.append("closed")

    def open_key(root, path, reserved, access):
        opened.append((root, path, reserved, access))
        return Key()

    def query(key, name):
        if name == "LanMode":
            raise FileNotFoundError(name)
        return {"UpdateMode": ("managed", 1), "DataRoot": (r"D:\%USERNAME%", 2)}[name]
    monkeypatch.setitem(sys.modules, "winreg", types.SimpleNamespace(
        HKEY_LOCAL_MACHINE="HKLM", KEY_READ=0x20019, KEY_WOW64_64KEY=0x100, OpenKey=open_key, QueryValueEx=query))
    assert policy.registry_values() == {"UpdateMode": "managed", "DataRoot": r"D:\%USERNAME%"}
    assert opened == [("HKLM", r"SOFTWARE\Policies\EduBotics", 0, 0x20119), "closed"]

    def absent(*args):
        raise FileNotFoundError(2, "no key")
    monkeypatch.setattr(sys.modules["winreg"], "OpenKey", absent)
    assert policy.registry_values() == {}


class Disks(fake_dll.FakeDll):
    """``kernel32`` and ``cldapi``: ``D:\\`` is a stick, ``C:\\`` the disk of the PC, one folder of it OneDrive's."""

    def do_GetVolumePathNameW(self, path, root, size):
        if path[:1] not in "CD":
            return 0
        ctypes.memmove(root, ctypes.create_unicode_buffer(path[:3]), 4 * ctypes.sizeof(ctypes.c_wchar))
        return 1

    def do_GetVolumeInformationW(self, root, name, name_size, serial, longest, flags, file_system, size):
        assert root[1:] == ":\\" and size == 64, "without the backslash at its end Windows knows no root"
        ctypes.memmove(file_system, ctypes.create_unicode_buffer({"C": "NTFS", "D": "exFAT"}[root[0]]),
                       6 * ctypes.sizeof(ctypes.c_wchar))
        return 1

    def do_GetDriveTypeW(self, root):
        return {"C": 3, "D": 2}[root[0]]

    def do_CfGetSyncRootInfoByPath(self, path, kind, information, size, returned):
        assert kind == 0 and size == 8 and not path.endswith("max"), "asked of a folder that is there"
        return 0 if "OneDrive" in path else -2147024506                  # ERROR_CLOUD_FILE_NOT_UNDER_SYNC_ROOT


def test_what_windows_says_about_a_disk(monkeypatch):
    class Known(PureWindowsPath):
        def exists(self) -> bool:
            return self.name != "max"
    Disks().install(monkeypatch)
    monkeypatch.setattr(policy.sys, "platform", "win32")
    assert policy.volume_of(Known(r"C:\EduBotics\max")) == policy.Volume(policy.FIXED, "NTFS", False)
    assert policy.volume_of(Known(r"C:\Users\m\OneDrive\max")).synced
    assert policy.volume_of(Known(r"D:\max")) == policy.Volume(2, "exFAT", False)
    assert policy.volume_of(Known(r"Q:\max")).kind == 1


def test_any_value_of_the_registry_is_a_policy_or_a_german_refusal(private):
    """Only an administrator writes there, and a typing error of his is a sentence, never a crash of the start."""
    dice = random.Random(25)
    texts = [*hostile.TEXTS, r"D:\EduBotics\%USERSID%", r"D:\%USERNAME%\x", r"%USERSID%", r"D:%USERSID%", r"\\?\D:\%USERSID%", r"D:\..\%USERSID%",
             "D:\\%USERSID%\\" + "x" * 40_000, "D:\\a\nb\\%USERSID%", "D:\\\ud800\\%USERSID%", r"D:\%USERSID%\con<>|", 7, None, b"D:\\x", ["a", "b"], 1, 0]
    met = collections.Counter()
    for _ in range(2_000):
        keys = {name: dice.choice(texts) if dice.random() < 0.8 else hostile.junk(dice) for name in policy.NAMES if dice.random() < 0.8}
        try:
            decided = read(**keys)
        except policy.Refused as refusal:
            assert "EduBotics kann nicht starten" in str(refusal) and "IT" in str(refusal), keys
            met["refused"] += 1
        else:
            assert (decided.lan_mode, decided.update_mode in ("self", "managed")) == (keys.get("LanMode") == 1, True), keys
            met["decided"] += 1
    assert min(met.values()) > 200


def test_no_module_of_the_app_can_write_a_policy():
    """Whoever could write the key could open the iPad's way in for the whole school network."""
    writers = {"CreateKey", "CreateKeyEx", "SetValue", "SetValueEx", "DeleteKey", "DeleteKeyEx", "DeleteValue", "SaveKey",
               "LoadKey", "KEY_WRITE", "KEY_ALL_ACCESS", "KEY_SET_VALUE", "KEY_CREATE_SUB_KEY", "ConnectRegistry",
               "RegSetValueExW", "RegCreateKeyExW", "RegOpenKeyExW", "RegSetKeyValueW"}
    found, readers = [], []
    for root in ("engine", "capture", "host"):
        for path in sorted((ENGINE.parent / root).rglob("*.py")):
            tree = ast.parse(path.read_text("utf-8"))
            names = {node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute)}
            names |= {alias.name for node in ast.walk(tree) if isinstance(node, ast.ImportFrom) for alias in node.names}
            names |= {node.value for node in ast.walk(tree) if isinstance(node, ast.Constant) and isinstance(node.value, str)}
            found += [(path.name, name) for name in writers & names]
            if any("Policies" in name for name in names):
                readers.append(path.name)
    assert found == [] and readers == ["policy.py"]
