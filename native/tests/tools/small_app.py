# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""An app small enough to be installed fifty times (spec C, C7-01): the real installer, the real launcher, the real step for the robot's
folder and a real interpreter, and in the place of the app itself a few lines that write down that they ran.

    <Python 3.13 on Windows> small_app.py <folder> [<name>...]

makes ``<folder>\\<name>\\EduBotics_Setup_User.exe`` and ``..._Machine.exe`` for each of ``SETUPS``, or the ones named. ``test_installer.py`` installs them."""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import sys

REPO = Path(__file__).resolve().parents[3]
PACKAGING = REPO / "native" / "packaging"
# name: (version, what its self-test ends with, how long that takes, which installers)
SETUPS = {
    "4.0.0": ("4.0.0", 0, 0, ("User", "Machine")), "4.0.1": ("4.0.1", 0, 0, ("User", "Machine")), "4.0.2": ("4.0.2", 0, 0, ("User",)),
    "slow": ("4.0.3", 0, 3, ("User",)), "broken": ("4.0.9", 1, 0, ("User", "Machine")),
}
SIGNED, UNSIGNED = {"signed": ("4.0.5", 0, 0, ("User",))}, "unsigned.exe"      # only when named: EDUBOTICS_SIGN_CMD has to sign
SAYS_DE = "Ein Teil fehlt: „größer“."
INTERPRETER = ("python.exe", "pythonw.exe", "python3.dll", "python313.dll", "vcruntime140.dll", "vcruntime140_1.dll")
NOT_LIB = ("site-packages", "test", "idlelib", "tkinter", "turtledemo", "ensurepip", "venv", "__pycache__")

# Each run is a line of small-app.jsonl; the app lasts until small-app.end is there, and ends with the number in it.
APP = '''import json, os, pathlib, sys, time
home = pathlib.Path(sys.executable).parents[1]
folder = pathlib.Path(os.environ["LOCALAPPDATA"], "EduBoticsStation")
folder.mkdir(exist_ok=True)
with open(folder / "small-app.jsonl", "a") as journal:
    journal.write(json.dumps({"app": home.name, "pid": os.getpid()}) + "\\n")
while not (folder / "small-app.end").exists():
    time.sleep(0.05)
sys.exit(int((folder / "small-app.end").read_text()))
'''
SELFTEST = '''import sys, time
time.sleep({seconds})
print("Fenster: in Ordnung")
print({says!r})
sys.exit({code})
'''


def make_app(target: Path, version: str, code: int, seconds: int) -> None:
    base = Path(sys.base_prefix)
    for name in INTERPRETER:
        (target / "python").mkdir(parents=True, exist_ok=True)
        shutil.copyfile(base / name, target / "python" / name)
    shutil.copytree(base / "DLLs", target / "python" / "DLLs", ignore=shutil.ignore_patterns("_test*", "t*86t.dll", "_tkinter*"))
    shutil.copytree(base / "Lib", target / "python" / "Lib", ignore=shutil.ignore_patterns(*NOT_LIB))
    (target / "python-capture").mkdir()
    shutil.copyfile(base / "python.exe", target / "python-capture" / "python.exe")
    (target / "python" / "python313._pth").write_text("Lib\nDLLs\n..\\app\n", encoding="utf-8")
    for package in ("native/engine/edubotics_proc", "native/sandbox/edubotics_sandbox"):
        shutil.copytree(REPO / package, target / "app" / Path(package).name, ignore=shutil.ignore_patterns("__pycache__"))
    for name, text in {"app/edubotics_host/__init__.py": "", "app/edubotics_host/__main__.py": APP,
                       "app/edubotics_host/selftest.py": SELFTEST.format(seconds=seconds, says=SAYS_DE, code=code),
                       "sandbox/what-a-program-reads.txt": "x", "build.json": json.dumps({"version": version, "signed": False})}.items():
        (target / name).parent.mkdir(parents=True, exist_ok=True)
        (target / name).write_text(text, encoding="utf-8")
    for source, name in ((REPO / "robotis_ai_setup/gui/assets/icon.ico", "host/EduBotics.ico"),
                         (REPO / "robotis_ai_setup/installer/assets/license.txt", "licences/LICENSE.txt")):
        (target / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target / name)


def script(name: str, *arguments) -> None:
    subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(PACKAGING / name), *arguments], check=True)


def main() -> int:
    folder = Path(sys.argv[1]).resolve()
    for name in sys.argv[2:] or SETUPS:
        version, code, seconds, kinds = {**SETUPS, **SIGNED}[name]
        app = folder / name / "app"
        make_app(app, version, code, seconds)
        if name in SIGNED:                       # all of Python's own have a signature; this one has none
            shutil.copyfile(next(Path(sys.base_prefix, "Lib", "site-packages").rglob("t64.exe")), app / "sandbox" / UNSIGNED)
            script("sign.ps1", "-Folder", str(app))
        for kind in kinds:
            script("installers.ps1", "-App", str(app), "-Python", sys.executable, "-Output", str(folder / name), "-Only", kind, "-Fast")
        shutil.rmtree(app)
    return 0


if __name__ == "__main__":
    sys.exit(main())
