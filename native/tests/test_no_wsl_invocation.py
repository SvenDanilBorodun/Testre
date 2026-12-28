# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The native app leaves the earlier product alone (spec C, C7-05 acceptance 2; owner Q-C3): its recordings lie on a disk only it
can open, and a school may still need them.

Read from the source of everything that is built into the app: nothing speaks to WSL, and nobody names the folder of the
earlier product but the detector, which only looks, and the policy, which refuses it.
"""

from __future__ import annotations

import ast
from pathlib import Path
import re

import pytest

pytestmark = pytest.mark.depsfree
REPO = Path(__file__).resolve().parents[2]
TREES = ("engine", "host", "capture", "sandbox", "packaging")
SCRIPTS = {".ps1": "#", ".psm1": "#", ".sh": "#", ".iss": ";", ".c": "//", ".h": "//", ".cmd": "rem ", ".bat": "rem "}
LEFT_OUT = "native/engine/edubotics_sources.py"          # names every file the app does not have
DETECTOR, POLICY = "native/engine/edubotics_station/legacy_product.py", "native/engine/edubotics_station/policy.py"
# ``%LOCALAPPDATA%\EduBotics`` and the like: the name as a whole part of a path. The school's policy key has it too.
FOLDER = re.compile(r"(?<!Policies)(^|[\\/])EduBotics(?=$|[\\/\"'])")
# Where the bare name is no folder.
NAMES = {"native/engine/edubotics_station/netcheck.py": "the User-Agent", "native/engine/edubotics_station/school_proxy.py": "the User-Agent",
         DETECTOR: "the WSL distribution",
         POLICY: "OTHER_PRODUCT, below which no data may lie"}


def said_in_code(name: str, text: str) -> list:
    """The strings of a Python file without its docstrings, the lines of a script without its comment lines."""
    suffix = Path(name).suffix
    if suffix != ".py":
        lines = (line.strip() for line in text.splitlines())
        return [line for line in lines if not line.lower().startswith(SCRIPTS[suffix])]
    tree = ast.parse(text)
    docs = {id(node.body[0].value) for node in ast.walk(tree)
            if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body
            and isinstance(node.body[0], ast.Expr)}
    return [node.value for node in ast.walk(tree) if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docs]


def speaks_to_wsl(said: list) -> list:
    """``wsl.exe``, ``wslapi.dll``, its registry key: the letters stand in no code of ours."""
    return [text for text in said if re.search("wsl|lxss|--unregister", text, re.I)]


def sources() -> dict:
    found = {}
    for tree in TREES:
        for path in sorted((REPO / "native" / tree).rglob("*")):
            if path.suffix in (".py", *SCRIPTS) and not {"node_modules", "__pycache__", "build"} & set(path.parts):
                found[path.relative_to(REPO).as_posix()] = path.read_text("utf-8-sig")
    return found


def test_nothing_in_the_app_speaks_to_wsl():
    found = sources()
    assert len(found) > 150 and {Path(name).parts[1] for name in found} == set(TREES)
    speakers = {name: said for name, text in found.items() if (said := speaks_to_wsl(said_in_code(name, text)))}
    assert speakers == {DETECTOR: [r"Software\Microsoft\Windows\CurrentVersion\Lxss"], LEFT_OUT: ["wsl_bridge.py"]}, "it reads that key and nothing else"


def test_nobody_else_names_the_earlier_product_s_folder():
    found = sources()
    named = {name for name, text in found.items() if any(FOLDER.search(said) for said in said_in_code(name, text))}
    assert named == set(NAMES), "a new one: is it the folder with a school's recordings?"
    assert {name for name, text in found.items() if re.search(r"\bOTHER_PRODUCT\b", text)} == {DETECTOR, POLICY}


def test_the_detector_can_only_look():
    tree = ast.parse((REPO / DETECTOR).read_text("utf-8"))
    imported = {alias.name for node in ast.walk(tree) if isinstance(node, (ast.Import, ast.ImportFrom)) for alias in node.names}
    assert imported == {"annotations", "os", "Path", "policy", "winreg"}, "nothing that starts a process or deletes"
    used = {(node.value.id, node.attr) for node in ast.walk(tree) if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)}
    assert {name for of, name in used if of == "os"} == {"stat", "environ"}
    assert {name for of, name in used if of == "registry"} == {
        "HKEY_LOCAL_MACHINE", "HKEY_CURRENT_USER", "KEY_READ", "KEY_WOW64_32KEY", "KEY_WOW64_64KEY", "OpenKey", "EnumKey",
        "QueryInfoKey", "QueryValueEx"}


@pytest.mark.parametrize("name, text", [
    ("x.py", 'import subprocess\nsubprocess.run(["wsl", "-l"])'), ("x.py", 'WinDLL("wslapi")'),
    ("x.py", 'run(f"WSL.exe --unregister {name}")'), ("x.ps1", "  wsl --unregister EduBotics"),
    ("x.iss", 'Filename: "{sys}\\wsl.exe"; Parameters: "--export"')])
def test_a_call_of_wsl_is_seen(name, text):
    assert speaks_to_wsl(said_in_code(name, text))


@pytest.mark.parametrize("name, text", [
    ("x.py", 'shutil.rmtree(Path(local, "EduBotics", "wsl"))'), ("x.py", 'open(rf"{local}\\EduBotics\\.env")'),
    ("x.iss", 'Type: filesandordirs; Name: "{localappdata}\\EduBotics"'), ("x.ps1", "Remove-Item $env:ProgramData\\EduBotics\\logs")])
def test_the_folder_is_seen(name, text):
    assert any(FOLDER.search(said) for said in said_in_code(name, text))


@pytest.mark.parametrize("name, text", [
    ("x.py", '"""wsl.exe is never started: %LOCALAPPDATA%\\\\EduBotics\\\\ stays."""'), ("x.ps1", "# no wsl here, no \\EduBotics\\"),
    ("x.iss", 'DefaultDirName="{autopf}\\EduBotics Station"; Name: "{localappdata}\\EduBoticsStation"'),
    ("x.py", r'KEY = r"SOFTWARE\Policies\EduBotics"')])
def test_our_own_names_and_a_comment_are_not(name, text):
    said = said_in_code(name, text)
    assert not speaks_to_wsl(said) and not any(FOLDER.search(line) for line in said)
