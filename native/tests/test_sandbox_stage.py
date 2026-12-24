# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The sandbox's folder as ``native/packaging/stage_sandbox.py`` makes it (spec C, C6-03): an interpreter that knows the
standard library and nothing of the product, the runner, the linked Java. The Windows tests run on the real one; here its
parts are checked on a made-up base and, where there is a JDK 21, on this platform's Java."""

from __future__ import annotations

import json
from pathlib import Path
import runpy
import subprocess
import sys
import types
from xml.etree import ElementTree
import zipfile

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "native" / "packaging"))
sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import sandbox_rig  # noqa: E402
import stage_sandbox  # noqa: E402

WINDOWS = sys.platform == "win32"


@pytest.fixture
def base(tmp_path):
    """A staged base as ``stage_base.ps1`` leaves it: with a ``._pth`` that names the engine and the app."""
    root = tmp_path / "stage" / "python"
    for name in ("python.exe", "pythonw.exe", "python3.dll", "python313.dll", "vcruntime140.dll", "vcruntime140_1.dll",
                 "LICENSE.txt", "msvcp140.dll", "tcl/tcl8.6/init.tcl", "DLLs/_ctypes.pyd", "DLLs/libffi-8.dll",
                 "DLLs/_tkinter.pyd", "DLLs/tk86t.dll", "DLLs/_testcapi.pyd", "Lib/os.py", "Lib/__pycache__/os.cpython-313.pyc",
                 "Lib/turtle.py", "Lib/idlelib/run.py", "Lib/unittest/test.py", "Lib/site-packages/pip/__init__.py",
                 "Lib/xml/dom/tkinter", "Scripts/pip.exe"):
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text("" if name.endswith((".py", ".pyc")) else name, encoding="utf-8")
    for name in ("tzdata/__init__.py", "tzdata/zoneinfo/Europe/Berlin", "tzdata-2026.6.dist-info/licenses/LICENSE",
                 "numpy/__init__.py"):
        (root.parent / "site" / name).parent.mkdir(parents=True, exist_ok=True)
        (root.parent / "site" / name).touch()
    (root / "python313._pth").write_text("Lib\nDLLs\n..\\site\nC:\\app\\native\\engine\n", encoding="utf-8")
    return root


TAG = sys.implementation.cache_tag


def _files(folder: Path) -> set:
    return {path.relative_to(folder).as_posix() for path in folder.rglob("*") if path.is_file()}


@pytest.mark.depsfree
def test_the_students_interpreter_knows_the_standard_library_and_nothing_else(base, tmp_path):
    stage_sandbox.stage_python(base, tmp_path / "python")
    assert _files(tmp_path / "python") == {
        "python.exe", "python313.dll", "vcruntime140.dll", "vcruntime140_1.dll", "LICENSE.txt", "python313._pth",
        "DLLs/_ctypes.pyd", "DLLs/libffi-8.dll", "Lib/os.py", f"Lib/__pycache__/os.{TAG}.pyc",
        "Lib/unittest/test.py", f"Lib/unittest/__pycache__/test.{TAG}.pyc", "Lib/xml/dom/tkinter",
        "Lib/tzdata/__init__.py", f"Lib/tzdata/__pycache__/__init__.{TAG}.pyc", "Lib/tzdata/zoneinfo/Europe/Berlin",
        "Lib/tzdata-2026.6.dist-info/licenses/LICENSE", "Lib/sitecustomize.py",
        f"Lib/__pycache__/sitecustomize.{TAG}.pyc"}, "what is left out is left out at the top of Lib alone"
    lines = (tmp_path / "python" / "python313._pth").read_text(encoding="utf-8").splitlines()
    assert lines == ["Lib", "DLLs", "import site"], "no site-packages, no root of the app; ``site`` brings exit() and help()"


@pytest.mark.depsfree
def test_every_python_in_the_container_names_its_pipes_where_it_may(monkeypatch):
    """The staged ``sitecustomize``: the same name for the one that makes a pipe and the one that opens it; the robot's is made
    outside and keeps its name."""
    asked = []
    calls = {name: lambda *args, _name=name: asked.append((_name, *args)) or _name
             for name in ("CreateNamedPipe", "CreateFile", "WaitNamedPipe")}
    fake = types.SimpleNamespace(**calls)
    monkeypatch.setitem(sys.modules, "_winapi", fake)
    runpy.run_path(str(stage_sandbox.SITECUSTOMIZE))
    assert fake.CreateNamedPipe("\\\\.\\pipe\\pyc-1", 3) == "CreateNamedPipe"
    fake.WaitNamedPipe("\\\\.\\pipe\\pyc-1", 1000)
    fake.CreateFile("\\\\.\\pipe\\pyc-1", 0)
    fake.CreateFile("\\\\.\\pipe\\LOCAL\\meine", 0)
    fake.CreateFile("\\\\.\\pipe\\edubotics-rpc-1", 0)
    fake.CreateFile("notiz.txt", 0)
    assert asked == [("CreateNamedPipe", "\\\\.\\pipe\\LOCAL\\pyc-1", 3),
                     ("WaitNamedPipe", "\\\\.\\pipe\\LOCAL\\pyc-1", 1000),
                     ("CreateFile", "\\\\.\\pipe\\LOCAL\\pyc-1", 0),
                     ("CreateFile", "\\\\.\\pipe\\LOCAL\\meine", 0),
                     ("CreateFile", "\\\\.\\pipe\\edubotics-rpc-1", 0), ("CreateFile", "notiz.txt", 0)]


@pytest.mark.depsfree
def test_the_library_is_compiled_for_good(base, tmp_path):
    """The container may write no bytecode there, and the archive's own is older by its date than its sources: a program would
    compile what it imports anew at every start (measured: 61 ms instead of 10, and 135 instead of 22 for asyncio)."""
    stage_sandbox.stage_python(base, tmp_path / "python")
    for path in (tmp_path / "python" / "Lib").rglob("*.pyc"):
        assert path.read_bytes()[4:8] == b"\x01\0\0\0", f"{path.name}: valid by its hash and never looked at again"


@pytest.mark.depsfree
@pytest.mark.parametrize("missing", ["python313.dll", "../site/tzdata/__init__.py"])
def test_a_folder_that_is_no_staged_base_is_refused(base, tmp_path, missing):
    (base / missing).unlink()
    if "tzdata" in missing:
        import shutil
        shutil.rmtree(base.parent / "site" / "tzdata")
    with pytest.raises(stage_sandbox.Refused, match="tzdata" if "tzdata" in missing else missing):
        stage_sandbox.stage_python(base, tmp_path / "python")


@pytest.mark.depsfree
def test_the_runner_is_todays_and_its_library_is_compiled(tmp_path):
    stage_sandbox.stage_runner(tmp_path)
    tag = sys.implementation.cache_tag
    assert _files(tmp_path) == {"student_main.py", "runner_limits.py", "student_start.py", "lib/robot.py",
                                "lib/edubotics_debug.py", f"lib/__pycache__/robot.{tag}.pyc",
                                f"lib/__pycache__/edubotics_debug.{tag}.pyc"}
    runner = sandbox_rig.fake_sandbox.RUNNER
    for name in ("student_main.py", "runner_limits.py", "lib/robot.py", "lib/edubotics_debug.py"):
        assert (tmp_path / name).read_bytes() == (runner / name).read_bytes()
    # The supervisor and the container's shims stay outside: a program has no use for them.
    assert (tmp_path / "lib" / "__pycache__" / f"robot.{tag}.pyc").read_bytes()[4:8] == b"\x01\0\0\0", \
        "valid by its hash and never looked at again, whatever date an installer gives the source"


@pytest.mark.stack
@pytest.mark.skipif(sandbox_rig.java_home() is None, reason="no JDK 21 on this machine")
def test_the_linked_java_compiles_and_runs_the_runners_own(tmp_path, monkeypatch):
    started, run = [], stage_sandbox._run
    monkeypatch.setattr(stage_sandbox, "_run", lambda program, *rest: started.append(Path(program).stem) or run(program, *rest))
    stage_sandbox.stage_java(Path(sandbox_rig.java_home()), tmp_path / "jdk", tmp_path / "runner" / "edubotics.jar")
    ending = ".exe" if WINDOWS else ""
    modules = subprocess.run([str(tmp_path / "jdk" / "bin" / f"java{ending}"), "--list-modules"], capture_output=True,
                             text=True, check=True, timeout=120).stdout.split()
    names = {module.split("@")[0] for module in modules}
    # All of Java SE, and what else a program finds in today's container; no tool, and no module that is still an experiment
    # (it would write a warning at every start).
    assert {"java.se", "java.desktop", "java.logging", "java.net.http", "java.sql", "java.xml", "jdk.charsets", "jdk.compiler",
            "jdk.crypto.ec", "jdk.httpserver", "jdk.localedata", "jdk.management", "jdk.net", "jdk.random", "jdk.unsupported",
            "jdk.xml.dom"} <= names
    assert not {name for name in names if "incubator" in name or name in ("jdk.jlink", "jdk.jpackage", "jdk.attach")}, names
    assert started == ["jlink", "javac", "java"], "JDK's jar tool leaves a protected access list on its file, \
and the container cannot read it (runs 51450109919, 51465037725)"
    # A jar and no folder: javac looks into a folder only after it asked for its real path, which the container refuses.
    assert _files(tmp_path / "runner") == {"edubotics.jar"}
    with zipfile.ZipFile(tmp_path / "runner" / "edubotics.jar") as library:
        assert {"edubotics/Launcher.class", "edubotics/Robot.class"} <= set(library.namelist())


MANIFEST = (b'<assembly xmlns="urn:schemas-microsoft-com:asm.v1" manifestVersion="1.0"><asmv3:application>'
            b'<asmv3:windowsSettings xmlns:dpi1="x"><dpi1:dpiAware>true/PM</dpi1:dpiAware></asmv3:windowsSettings>'
            b'</asmv3:application><compatibility><application>'
            b'<supportedOS Id="{e2011457-1546-43c5-a5fe-008deee3d3f0}"></supportedOS>'
            b'<supportedOS Id="{35138b9a-5d96-4fbd-8e2d-a2440225f93a}"></supportedOS>'
            b'<supportedOS Id="{8e0f7a12-bfb3-4fe8-b9a5-48fd50a15a9a}"></supportedOS>'
            b'</application></compatibility></assembly>')


def _launcher(path: Path, manifest: bytes = MANIFEST, signature: bytes = b"signed" * 10) -> bytes:
    """What the change reads of an .exe: the place of the PE header, the directory's entry of the signature, the manifest."""
    head = bytearray(0x200)
    head[:2], head[0x3C:0x40] = b"MZ", (0x80).to_bytes(4, "little")
    head[0x80:0x84], head[0x98:0x9A] = b"PE\0\0", (0x20B).to_bytes(2, "little")
    body = b"code" * 8 + manifest + b"PADDINGXX"
    if signature:
        head[0x98 + 144:0x98 + 152] = (len(head) + len(body)).to_bytes(4, "little") + len(signature).to_bytes(4, "little")
    path.write_bytes(bytes(head) + body + signature)
    return bytes(head) + body


@pytest.mark.depsfree
def test_javas_launchers_speak_utf8_on_every_pc(tmp_path):
    """They ask Windows for their own path and their command line in the PC's code page, and a name outside it, „Łukasz“ on a
    German PC, is a path nobody finds (run 51416650373). The manifest names the page; nothing of the file moves."""
    before = _launcher(tmp_path / "java.exe")
    stage_sandbox.speak_utf8(tmp_path / "java.exe")
    after = (tmp_path / "java.exe").read_bytes()
    assert len(after) == len(before), "the signature, which the change breaks, is off, and nothing else"
    assert after[0x98 + 144:0x98 + 152] == bytes(8)
    start, end = after.index(b"<assembly"), after.index(b"</assembly>")
    root = ElementTree.fromstring(after[start:end + 11].replace(b"asmv3:", b"").replace(b"dpi1:", b""))
    page = "{http://schemas.microsoft.com/SMI/2019/WindowsSettings}activeCodePage"
    assert [found.text for found in root.iter(page)] == ["UTF-8"] and root.find(".//{*}windowsSettings/" + page) is not None
    assert after.replace(after[start:end], b"").replace(bytes(8), b"") == before.replace(
        before[start:end], b"").replace(before[0x98 + 144:0x98 + 152], b"").replace(bytes(8), b"")
    assert after.count(b"supportedOS Id") == 1, "Vista's and 7's entries made room"


@pytest.mark.depsfree
@pytest.mark.parametrize("manifest, says", [
    (MANIFEST.replace(b"</asmv3:windowsSettings>", b""), "no place"), (b"none", "no manifest"),
    (MANIFEST.replace(b"supportedOS", b"supportedXX"), "no room")])
def test_a_launcher_that_is_built_another_way_ends_the_stage(tmp_path, manifest, says):
    """A later JDK's, say: nobody finds out from a student whose name has a ş in it."""
    _launcher(tmp_path / "java.exe", manifest)
    with pytest.raises(stage_sandbox.Refused, match=says):
        stage_sandbox.speak_utf8(tmp_path / "java.exe")


@pytest.mark.depsfree
def test_a_step_that_fails_ends_the_stage():
    with pytest.raises(stage_sandbox.Refused, match="ended with 3: warum"):
        stage_sandbox._run(sys.executable, "-c", "import sys; print('warum', file=sys.stderr); sys.exit(3)")


@pytest.mark.depsfree
def test_the_pin_is_one_release_of_temurin_21():
    pin = json.loads(stage_sandbox.PIN.read_text(encoding="utf-8"))
    number = pin["version"]
    assert pin["schema"] == "edubotics-jdk-pin/1" and number.startswith("21.")
    assert pin["archive_root"] == f"jdk-{number}"
    assert pin["file"] == f"OpenJDK21U-jdk_x64_windows_hotspot_{number.replace('+', '_')}.zip"
    assert pin["url"] == (f"https://github.com/adoptium/temurin21-binaries/releases/download/jdk-{number.replace('+', '%2B')}"
                          f"/{pin['file']}")
    assert len(pin["sha256"]) == 64 and set(pin["sha256"]) <= set("0123456789abcdef")


@pytest.mark.depsfree
@pytest.mark.parametrize("what, reason", [("another hash", "hashes to"), ("a path that leaves", "holds '../evil'")])
def test_a_jdk_that_is_not_the_pins_is_not_unpacked(tmp_path, monkeypatch, what, reason):
    import hashlib
    import io

    packed = io.BytesIO()
    with zipfile.ZipFile(packed, "w") as archive:
        archive.writestr("jdk-x/bin/java.exe", "x")
        if what == "a path that leaves":
            archive.writestr("../evil", "x")
    data = packed.getvalue()
    pin = tmp_path / "jdk.pin"
    pin.write_text(json.dumps({"file": "j.zip", "url": "https://example.invalid/j.zip", "archive_root": "jdk-x",
                               "sha256": "0" * 64 if what == "another hash" else hashlib.sha256(data).hexdigest()}),
                   encoding="utf-8")
    monkeypatch.setattr(stage_sandbox, "PIN", pin)
    monkeypatch.setattr(stage_sandbox.urllib.request, "urlopen", lambda url, timeout: io.BytesIO(data))
    (tmp_path / "down").mkdir()
    with pytest.raises(stage_sandbox.Refused, match=reason):
        stage_sandbox.fetch_jdk(tmp_path / "down")
    assert not (tmp_path / "down" / "jdk-x").exists() and not (tmp_path / "evil").exists()


@pytest.mark.depsfree
def test_a_stage_is_built_from_nothing(base, tmp_path, capsys):
    (tmp_path / "da").mkdir()
    (tmp_path / "da" / "alt.txt").touch()
    assert stage_sandbox.main(["--destination", str(tmp_path / "da"), "--python", str(base)]) == 1
    assert "is not empty" in capsys.readouterr().err
