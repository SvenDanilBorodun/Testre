# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Whether the earlier product is still on this PC, and what a school is told of it (spec C, C7-05).

A small registry answers in Windows' place, with winreg's own functions and errors; the last tests ask the real one, on the
Windows leg. What must never happen: „cannot be read“ taken for „is not there“, and a sentence that is not so.
"""

from __future__ import annotations

import itertools
from pathlib import Path
import re
import sys
import uuid

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(REPO / "native" / "engine"), str(REPO / "native" / "protocol")]
import reference_paths  # noqa: E402
from edubotics_station import legacy_product, texts_de  # noqa: E402
from edubotics_station.legacy_product import ABSENT, PRESENT, UNKNOWN  # noqa: E402

ON_WINDOWS = pytest.mark.windows
READ, VIEW_64, VIEW_32 = 0x20019, 0x100, 0x200
DENIED = PermissionError(13, "Access is denied")


class Key(dict):
    """A key of the stand-in: its values, and its sub-keys under ``keys``."""

    def __init__(self, values=(), keys=()) -> None:
        super().__init__(values)
        self.keys_below = dict(keys)

    def __enter__(self):
        return self

    def __exit__(self, *exc) -> None:
        pass


class Registry:
    """winreg, as far as the detector uses it. ``at``: {(hive, path, view or 0): a ``Key``, or the error of opening it}. It
    has no function that writes, and refuses every right but reading."""

    HKEY_LOCAL_MACHINE, HKEY_CURRENT_USER = "HKLM", "HKCU"
    KEY_READ, KEY_WOW64_64KEY, KEY_WOW64_32KEY = READ, VIEW_64, VIEW_32

    def __init__(self, at: dict) -> None:
        self.at = at

    def OpenKey(self, key, sub_key, reserved=0, access=READ):  # noqa: N802
        assert access & ~(VIEW_64 | VIEW_32) == READ, "nothing here may write"
        if isinstance(key, Key):
            found = key.keys_below.get(sub_key, FileNotFoundError(2, "not found"))
        else:
            found = self.at.get((key, sub_key, access & (VIEW_64 | VIEW_32)), FileNotFoundError(2, "not found"))
        if isinstance(found, OSError):
            raise found
        return found

    def QueryInfoKey(self, key):  # noqa: N802
        return len(key.keys_below), len(key), 0

    def EnumKey(self, key, index):  # noqa: N802
        return list(key.keys_below)[index]

    def QueryValueEx(self, key, name):  # noqa: N802
        if name not in key:
            raise FileNotFoundError(2, "not found")
        return key[name], 1


def distributions(**names) -> Key:
    """The account's registered ones: {the GUID's stand-in: the name, or the error of opening its key}."""
    return Key(keys={guid: name if isinstance(name, OSError) else Key({"DistributionName": name} if name else {})
                     for guid, name in names.items()})


def asked(installed_64=None, installed_32=None, lxss=None, env=None) -> tuple:
    """``(state, message)`` over a PC of these answers: ``None`` is not there, an error is what Windows says instead."""
    at = {("HKLM", legacy_product.UNINSTALL, VIEW_64): installed_64, ("HKLM", legacy_product.UNINSTALL, VIEW_32): installed_32,
          ("HKCU", legacy_product.LXSS, 0): lxss}
    looked = []

    def stat(path):
        looked.append(Path(path))
        if env is None:
            raise FileNotFoundError(2, "not found")
        if isinstance(env, OSError):
            raise env
    found = legacy_product.detect(Registry({place: key for place, key in at.items() if key is not None}), stat, Path("L"))
    assert looked == [Path("L") / "EduBotics" / ".env"], "the one file it asks for, once"
    return found


YES, NO, UNREAD = "found", "not found", "cannot be read"
INSTALLED = {YES: Key(), NO: None, UNREAD: DENIED}
DISTRO = {YES: distributions(a="Ubuntu", b="EduBotics"), NO: distributions(a="Ubuntu"), UNREAD: DENIED}
ENV = {YES: True, NO: None, UNREAD: DENIED}


@pytest.mark.depsfree
@pytest.mark.parametrize("signals", list(itertools.product((YES, NO, UNREAD), repeat=3)), ids=", ".join)
def test_the_answer_to_every_three_signals(signals):
    """All 27. The rules are written here a second time, from the package's text and not from the code."""
    program, disk, used = signals
    state, message = asked(installed_32=INSTALLED[program], lxss=DISTRO[disk], env=ENV[used])
    assert state == (PRESENT if YES in signals else UNKNOWN if UNREAD in signals else ABSENT)
    if program == YES:
        expected = texts_de.LEGACY_PRODUCT_FOUND_DE
    elif UNREAD in signals:                      # „is there“ and „is gone“ would both be guesses
        expected = texts_de.LEGACY_PRODUCT_MAYBE_DE
    elif disk == YES:
        expected = texts_de.LEGACY_PRODUCT_DATA_ONLY_DE
    else:
        expected = texts_de.LEGACY_PRODUCT_GONE_DE if used == YES else ""
    assert message == expected


@pytest.mark.depsfree
@pytest.mark.parametrize("where", ["installed_64", "installed_32", "lxss", "env"])
def test_an_unreadable_registry_is_never_reported_as_absent(where):
    assert asked(**{where: DENIED}) == (UNKNOWN, texts_de.LEGACY_PRODUCT_MAYBE_DE)


@pytest.mark.depsfree
def test_the_program_is_found_in_either_view():
    """It installs in 32-bit mode, so its entry stands in the 32-bit view; one unreadable view hides nothing of the other."""
    for one, other in itertools.permutations(("installed_64", "installed_32")):
        for beside in (None, DENIED):
            assert asked(**{one: Key(), other: beside})[1] == texts_de.LEGACY_PRODUCT_FOUND_DE


@pytest.mark.depsfree
def test_a_pc_without_wsl_or_with_other_distributions_has_no_disk_of_ours():
    assert asked(lxss=None) == asked(lxss=distributions()) == asked(lxss=distributions(a="Ubuntu", b="EduBotics2", c=None)) == (ABSENT, "")


@pytest.mark.depsfree
def test_one_distribution_that_cannot_be_read_does_not_hide_ours():
    assert asked(lxss=distributions(a=DENIED, b="EduBotics"))[1] == texts_de.LEGACY_PRODUCT_DATA_ONLY_DE
    assert asked(lxss=distributions(a=DENIED, b="Ubuntu"))[0] == UNKNOWN
    assert asked(lxss=distributions(a=FileNotFoundError(2, "gone since it was listed"), b="Ubuntu"))[0] == ABSENT


@pytest.mark.depsfree
def test_the_names_are_the_earlier_product_s_own():
    """Read from its installer and its program, which C7-06 takes from ``main``: this test goes with them, the names do not change."""
    installer = Path(reference_paths.abspath(reference_paths.WSL_INSTALLER)).read_text("utf-8-sig")
    (app_id,) = re.findall(r"^AppId=\{(\{[0-9A-F-]+\})\s*$", installer, re.M)
    assert legacy_product.UNINSTALL == rf"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\{app_id}_is1"
    assert not re.search(r"^ArchitecturesInstallIn64BitMode", installer, re.M)
    constants = Path(reference_paths.abspath(reference_paths.GUI_APP), "constants.py").read_text("utf-8")
    assert f'WSL_DISTRO_NAME = os.environ.get("EDUBOTICS_WSL_DISTRO", "{legacy_product.DISTRO}")' in constants
    assert re.search(r'os\.path\.join\(\w+, "EduBotics", "\.env"\)', constants), "the file its program writes for each account"


@pytest.mark.depsfree
def test_the_new_app_is_never_taken_for_the_earlier_one():
    """Its installer has an id and folders of its own (C7-01): what it leaves on a PC changes none of the three answers."""
    at = {("HKLM", legacy_product.UNINSTALL.replace("B7E3F2A1", "00000000"), view): Key() for view in (VIEW_64, VIEW_32)}
    there = {Path("L/EduBoticsStation/settings.json"), Path("L/EduBoticsStation/.env"), Path("L/Programs/EduBotics Station/EduBotics.exe")}

    def stat(path):
        if Path(path) not in there:
            raise FileNotFoundError(2, "not found")
    assert legacy_product.detect(Registry(at), stat, Path("L")) == (ABSENT, "")


@pytest.mark.depsfree
def test_no_sentence_promises_that_anything_is_taken_over():
    said = {name: getattr(texts_de, name) for name in vars(texts_de) if name.startswith("LEGACY_PRODUCT_")}
    assert len(said) == 4
    for name, text in said.items():
        assert "keine Datensätze und keine Kalibrierung" in text, name
        assert not re.search(r"\bWSL\b|Distro|Docker|Container|Registr", text), f"{name}: no word a teacher has never heard"
    for name in ("LEGACY_PRODUCT_FOUND_DE", "LEGACY_PRODUCT_MAYBE_DE"):
        upload, uninstall = said[name].index("Hugging Face hoch"), said[name].index("deinstalliert")
        assert upload < uninstall and "OMX" in said[name], "first the upload; and whoever has an OMX keeps the earlier version"


@pytest.mark.depsfree
@pytest.mark.skipif(sys.platform == "win32", reason="a developer's computer without a registry")
def test_a_computer_without_a_registry_has_no_earlier_product():
    assert legacy_product.now() == (ABSENT, "")


# ── the real registry ──────────────────────────────────────────────────────────────────────────────────────────

@pytest.fixture
def place(monkeypatch):
    """A place of this test's own in the account's registry, where the detector looks instead of Windows' own; and no program is
    installed, also on a computer that has the earlier product."""
    import winreg

    root = rf"Software\EduBoticsTest-{uuid.uuid4().hex}"
    monkeypatch.setattr(legacy_product, "LXSS", rf"{root}\Lxss")
    monkeypatch.setattr(legacy_product, "UNINSTALL", root)
    yield root

    def remove(path):
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
            below = [winreg.EnumKey(key, number) for number in range(winreg.QueryInfoKey(key)[0])]
        for name in below:
            remove(rf"{path}\{name}")
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, path)
    try:
        remove(root)
    except FileNotFoundError:                    # the test made none
        pass


@ON_WINDOWS
def test_windows_own_answers(place, tmp_path, monkeypatch):
    import winreg

    def seen(stat=Path.stat):
        return legacy_product.detect(winreg, stat, tmp_path)
    assert seen() == (ABSENT, "")
    for number, name in enumerate(("Ubuntu", "EduBotics")):
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"{place}\Lxss\{{{number}}}") as key:
            winreg.SetValueEx(key, "DistributionName", 0, winreg.REG_SZ, name)
        assert seen()[0] == (PRESENT if name == "EduBotics" else ABSENT)
    assert seen()[1] == texts_de.LEGACY_PRODUCT_DATA_ONLY_DE
    monkeypatch.setattr(legacy_product, "LXSS", rf"{place}\nothing")
    (tmp_path / "EduBotics").mkdir()
    assert seen() == (ABSENT, "")
    (tmp_path / "EduBotics" / ".env").write_text("x")
    assert seen() == (PRESENT, texts_de.LEGACY_PRODUCT_GONE_DE)
    monkeypatch.setattr(legacy_product, "UNINSTALL", r"SOFTWARE\Microsoft\Windows\CurrentVersion")        # one every Windows has
    assert seen() == (PRESENT, texts_de.LEGACY_PRODUCT_FOUND_DE)


@ON_WINDOWS
def test_a_key_windows_refuses_is_not_a_missing_one(place, tmp_path, monkeypatch):
    """``HKLM\\SECURITY`` is SYSTEM's alone: an administrator is refused as well."""
    import winreg

    with pytest.raises(PermissionError):
        winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, "SECURITY", 0, winreg.KEY_READ)
    monkeypatch.setattr(legacy_product, "UNINSTALL", "SECURITY")
    assert legacy_product.detect(winreg, Path.stat, tmp_path) == (UNKNOWN, texts_de.LEGACY_PRODUCT_MAYBE_DE)
