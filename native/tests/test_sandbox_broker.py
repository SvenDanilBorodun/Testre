# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The sandbox's broker, from a ``start`` on its control pipe to an empty folder (spec C, C6-03).

Every test runs a real program of a student through the product's broker. On Windows it runs in the product's container and
job; elsewhere behind ``fake_sandbox``, where only the wall is missing (``sandbox_rig``).
"""

from __future__ import annotations

import inspect
import mmap
import os
from pathlib import Path
import sys
import threading
import time

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import fake_sandbox  # noqa: E402
import sandbox_rig  # noqa: E402
from sandbox_rig import WINDOWS, product  # noqa: E402

from edubotics_sandbox import run, run_folder, texts_de, win_limits, win_spawn  # noqa: E402


TOO_MANY = texts_de.PROCESSES_DE.format(count=win_limits.MAX_PROCESSES)


def needs_java(test):
    """On Windows the pinned JDK is always there; elsewhere whoever has one runs these too. CI's bare interpreter, where a
    ``depsfree`` test may not skip, does not."""
    return pytest.mark.stack(pytest.mark.skipif(not WINDOWS and sandbox_rig.java_home() is None,
                                                reason="no JDK 21 on this machine")(test))


@pytest.fixture
def rig(monkeypatch, tmp_path):
    with sandbox_rig.rig(monkeypatch, tmp_path) as made:
        yield made


# ── a program and its end ──────────────────────────────────────────────────

@pytest.mark.depsfree
def test_a_python_program_says_calls_and_ends(rig):
    program = rig.run("import robot\nrobot.log('hallo')\nprint('Größe')\n")
    assert program.said == ["Größe"] and program.end == {"ev": "exited", "code": 0}, program.story()
    assert ("log", ["hallo"]) in program.calls and program.report == {"kind": "ok"}, program.story()
    assert program.events[0][1] == {"ev": "started", "run_id": program.run_id}
    assert rig.folder() == []


@needs_java
def test_a_java_program_says_calls_and_ends(rig):
    program = rig.run("import edubotics.Robot;\npublic class Main {\n  public static void main(String[] a) {\n"
                      "    Robot.log(\"hallo\");\n    System.out.println(\"Größe\");\n  }\n}\n", "java")
    assert program.said == ["Größe"] and program.end == {"ev": "exited", "code": 0}, program.story()
    assert ("log", ["hallo"]) in program.calls and rig.folder() == []


@pytest.mark.depsfree
def test_a_fault_is_reported_at_its_file_and_line_in_a_folder(rig):
    program = rig.run({"main.py": "from pkg import helfer\nhelfer.teile(0)\n",
                       "pkg/helfer.py": "def teile(n):\n    return 1 / n\n"})
    assert program.end == {"ev": "exited", "code": 1}
    assert {key: program.report[key] for key in ("kind", "file", "line")} == {
        "kind": "zero_division", "file": "pkg/helfer.py", "line": 2}, program.story()


@needs_java
@pytest.mark.parametrize("files, file, line, text", [
    ({"Main.java": "public class Main {\n  public static void main(String[] a) {\n    int x = ;\n  }\n}\n"},
     "Main.java", 3, "illegal start of expression"),
    ({"Main.java": "public class Main {\n  public static void main(String[] a) {\n    tiere.Hund.belle();\n  }\n}\n",
      "tiere/Hund.java": "package tiere;\npublic class Hund {\n  public static void belle() {\n    lauter();\n  }\n}\n"},
     "tiere/Hund.java", 4, "cannot find symbol — symbol: method lauter()"),
])
def test_a_compile_error_has_javacs_words_file_and_line(rig, files, file, line, text):
    assert rig.run(files, "java").end == {"ev": "compile_error", "file": file, "line": line, "text": text}


@pytest.mark.depsfree
@pytest.mark.parametrize("code, seen", [(0, 0), (3, 3)])
def test_an_exit_code_arrives(rig, code, seen):
    assert rig.run(f"import sys\nsys.exit({code})\n").end == {"ev": "exited", "code": seen}


@pytest.mark.depsfree
def test_nothing_of_a_run_is_there_for_the_next(rig):
    """Files in the run's folder, in the temp folder and beside both, which is all the container may write."""
    rig.run("import os, tempfile\nopen('hier.txt', 'w').close()\nos.makedirs('../daneben/tief')\n"
            "open('../daneben/tief/x', 'w').close()\nopen('../Temp/geteilt.txt', 'w').close()\ntempfile.mkstemp()\n")
    assert rig.folder() == [] and os.listdir(os.path.join(rig.container.folder, "Temp")) == []


@pytest.mark.depsfree
def test_temporary_files_land_in_the_runs_folder_and_a_childs_too(rig):
    """Owner R1: Windows points every contained program at one folder for the whole account."""
    program = rig.run(
        "import os, subprocess, sys, tempfile\n"
        "here = os.getcwd()\n"
        "print(tempfile.tempdir == here == tempfile.gettempdir(),\n"
        "      [os.environ[name] == here for name in ('TMPDIR', 'TEMP', 'TMP')])\n"
        "print(subprocess.run([sys.executable, '-I', '-c', 'import tempfile; print(tempfile.gettempdir())'],\n"
        "                     capture_output=True, text=True).stdout.strip() == here)\n")
    assert program.said == ["True [True, True, True]", "True"], program.story()


# ── what must work ─────────────────────────────────────────────────────────

# Each prints „ok“. One that waits for ever, because the container refused what it waits for, is ended by the test.
WORKS = {
    "modules": "import ctypes, socket, subprocess, sys, sqlite3, hashlib, ssl, decimal, zoneinfo\n"
               "print('ok' if hasattr(sys, 'monitoring') else 'no')\n",
    "a temporary file": "import tempfile\nwith tempfile.TemporaryFile() as file:\n    file.write(b'x')\n    file.seek(0)\n"
                        "    print('ok' if file.read() == b'x' else 'no')\n",
    "a thread": "import threading\ndone = []\nthread = threading.Thread(target=done.append, args=(1,))\n"
                "thread.start()\nthread.join()\nprint('ok' if done else 'no')\n",
    "a child": "import subprocess, sys\nprint(subprocess.run([sys.executable, '-c', 'print(\"ok\")'],\n"
               "                     capture_output=True, text=True).stdout.strip())\n",
    "a socket pair": "import socket\none, two = socket.socketpair()\none.sendall(b'ok')\nprint(two.recv(2).decode())\n",
    "asyncio": "import asyncio\nasync def main():\n    await asyncio.sleep(0.01)\n    print('ok')\nasyncio.run(main())\n",
    "a pipe of multiprocessing": "import multiprocessing\none, two = multiprocessing.Pipe()\none.send('ok')\n"
                                 "print(two.recv())\n",
    "a pool of processes": "import concurrent.futures\ndef twice(n):\n    return 2 * n\nif __name__ == '__main__':\n"
                           "    with concurrent.futures.ProcessPoolExecutor(2) as pool:\n"
                           "        print('ok' if list(pool.map(twice, [1, 2])) == [2, 4] else 'no')\n",
}


@pytest.mark.depsfree
@pytest.mark.parametrize("what", WORKS)
def test_a_python_program_can(rig, what, record_property):
    program = rig.start(WORKS[what])
    try:
        program.until(lambda: program.report or program.said, 45.0)
        waited = False
    except AssertionError:
        rig.ask({"ev": "kill", "run_id": program.run_id})
        waited = True
    program.wait()
    record_property(what, "never comes back" if waited else str(program.said or program.report))
    assert program.said == ["ok"], ("it waits for ever: " if waited else "") + program.story()


@needs_java
def test_a_java_program_can(rig, record_property):
    program = rig.run(
        "import java.io.File;\n"
        "import java.nio.channels.Selector;\n"
        "public class Main {\n"
        "    interface Versuch { void tun() throws Exception; }\n"
        "    static void versuche(String name, Versuch versuch) {\n"
        "        try {\n"
        "            versuch.tun();\n"
        "            System.out.println(name + \" ok\");\n"
        "        } catch (Throwable t) {\n"
        "            System.out.println(name + \" \" + t);\n"
        "        }\n"
        "    }\n"
        "    public static void main(String[] args) {\n"
        "        versuche(\"Datei\", () -> {\n"
        "            File file = java.nio.file.Files.createTempFile(\"versuch\", \".txt\").toFile();\n"
        "            if (!file.getParentFile().getCanonicalPath().equals(new File(\".\").getCanonicalPath())) {\n"
        "                throw new Exception(\"in \" + file);\n"
        "            }\n"
        "            file.delete();\n"
        "        });\n"
        "        versuche(\"Selektor\", () -> Selector.open().close());\n"
        "        versuche(\"Faden\", () -> { Thread t = new Thread(() -> { }); t.start(); t.join(); });\n"
        "        versuche(\"Prozess\", () -> new ProcessBuilder(ProcessHandle.current().info().command().get(),\n"
        "                                                      \"-version\").start().waitFor());\n"
        "    }\n"
        "}\n", "java")
    record_property("java", str(program.said))
    assert program.said == ["Datei ok", "Selektor ok", "Faden ok", "Prozess ok"], program.story()


@pytest.mark.depsfree
def test_a_residual_nul_is_open_to_no_container(rig, record_property):
    """``subprocess.DEVNULL`` with it. Windows gives the device no entry for containers, and only an administrator could
    (docs/KNOWN-ISSUES.md). Red here means: this Windows opens it, and the residual is one no more."""
    program = rig.run("import os\ntry:\n    open(os.devnull).close()\n    print('ok')\n"
                      "except PermissionError as error:\n    print('verweigert', error.errno)\n")
    record_property("nul", str(program.said))
    assert program.said == (["verweigert 13"] if WINDOWS else ["ok"]), program.story()


@needs_java
def test_a_residual_javas_older_temporary_file(rig, record_property):
    """``File.createTempFile`` asks the drive's root for its longest name (jdk21u ``getNameMax0``), which a container may not;
    ``Files.createTempFile`` does not (``test_a_java_program_can``)."""
    program = rig.run("public class Main {\n  public static void main(String[] a) {\n    try {\n"
                      "      System.out.println(java.io.File.createTempFile(\"abc\", null).exists());\n"
                      "    } catch (java.io.IOException e) {\n      System.out.println(\"verweigert\");\n    }\n  }\n}\n", "java")
    record_property("File.createTempFile", str(program.said or program.errors))
    assert program.said == (["verweigert"] if WINDOWS else ["true"]), program.story()


# What a program of today's lessons finds in today's container (asked there, 2026-12-23), line by line.
JAVA_AS_TODAY = """import java.awt.Color;
import java.awt.Point;
import java.util.Locale;
import java.util.logging.Logger; public class Main {
    public static void main(String[] args) throws Exception {
        Logger.getLogger("lehrer").info("notiert");
        System.out.println(new Point(1, 2) + " " + Color.RED);
        System.out.println(new java.awt.image.BufferedImage(4, 4, 2).createGraphics().getClass().getSimpleName());
        System.out.println(new java.sql.Timestamp(0).getTime());
        System.out.println(javax.xml.parsers.DocumentBuilderFactory.newInstance().newDocumentBuilder().newDocument().getNodeName());
        System.out.println(java.net.http.HttpClient.newHttpClient().version());
        System.out.println(java.net.http.HttpRequest.newBuilder(java.net.URI.create("http://localhost/")).build().method());
        System.out.println(Class.forName("com.sun.net.httpserver.HttpServer").getSimpleName());
        System.out.println(java.util.random.RandomGenerator.getDefault() != null);
        System.out.println(Locale.getDefault() + " " + String.format("%.2f", 1.5));
        System.out.println(String.format(Locale.GERMANY, "%,.2f", 1234.5) + " "
            + java.time.Month.MARCH.getDisplayName(java.time.format.TextStyle.FULL, Locale.GERMAN));
        System.out.println(java.nio.charset.Charset.forName("Big5").name());
        System.out.println(System.getProperty("java.awt.headless"));
        try {
            new javax.swing.JFrame();
        } catch (java.awt.HeadlessException e) {
            System.out.println("kein Fenster");
        }
    }
}
"""
SAYS_TODAY = ["java.awt.Point[x=1,y=2] java.awt.Color[r=255,g=0,b=0]", "SunGraphics2D", "0", "#document", "HTTP_2", "GET",
              "HttpServer", "true", "en_US 1.50", "1.234,50 März", "Big5", "true", "kein Fenster"]


@needs_java
def test_a_java_program_of_todays_lessons_runs_as_it_does_today(rig):
    program = rig.run(JAVA_AS_TODAY, "java")
    assert program.said == SAYS_TODAY and program.end == {"ev": "exited", "code": 0}, program.story()
    assert any("INFO: notiert" in line for line in program.errors), program.errors


PYTHON_AS_TODAY = """
import argparse, array, asyncio, bisect, calendar, collections, colorsys, csv, dataclasses, datetime, decimal, difflib, enum
import fractions, functools, glob, gzip, hashlib, heapq, html, http.server, itertools, json, locale, logging, math, operator
import pathlib, pickle, platform, pprint, queue, random, re, sched, secrets, shelve, shutil, socket, sqlite3, ssl, statistics
import string, struct, textwrap, threading, time, timeit, tomllib, traceback, types, typing, unittest, urllib.request, uuid
import wave, weakref, xml.etree.ElementTree, zipfile, zoneinfo
print(datetime.datetime(2026, 7, 1, tzinfo=zoneinfo.ZoneInfo('Europe/Berlin')).utcoffset())
print(datetime.date(2026, 3, 1).strftime('%B'), f'{1.5:.2f}')
print(open('x.txt', 'w').encoding, open('x.txt').encoding)
print(sorted(name for name in ('copyright', 'credits', 'exit', 'help', 'license', 'quit') if name in dir(__builtins__)
             or name in __builtins__))
exit()
print('nie')
"""


@pytest.mark.depsfree
def test_a_python_program_of_todays_lessons_runs_as_it_does_today(rig):
    program = rig.run(PYTHON_AS_TODAY)
    assert program.said[0] == "2:00:00" and program.said[1] == "March 1.50", program.story()
    assert [name.lower() for name in program.said[2].split()] == ["utf-8", "utf-8"]
    assert program.said[3:] == ["['copyright', 'credits', 'exit', 'help', 'license', 'quit']"], program.story()
    assert program.end == {"ev": "exited", "code": 0}


# What a program of today's lessons asks of its surroundings, and Windows answers from names in the environment.
PYTHON_AT_HOME = """
import getpass, os, subprocess, sys
from pathlib import Path
print(subprocess.run([sys.executable, '-c', "print('Größe')"], capture_output=True, text=True).stdout.strip())
subprocess.run([sys.executable, '-c', "print('Größe')"])
print(os.system('echo hallo'))
print(getpass.getuser())
print(Path.home().is_dir(), os.path.expanduser('~/x.txt') != '~/x.txt')
"""


@pytest.mark.windows
def test_a_program_is_at_home_as_it_is_today(rig):
    """Windows' names; elsewhere the stand-in's program has this system's."""
    program = rig.run(PYTHON_AT_HOME)
    assert program.said == ["Größe", "Größe", "hallo", "0", "runner", "True True"], program.story()


# Everything of Python's library that makes a named pipe on Windows, in the program and in a process it starts.
PYTHON_PIPES = """
import asyncio, multiprocessing, sys
from concurrent.futures import ProcessPoolExecutor
def twice(n):
    return 2 * n
async def child():
    process = await asyncio.create_subprocess_exec(sys.executable, '-I', '-c', 'print(3)', stdout=asyncio.subprocess.PIPE)
    return int((await process.communicate())[0])
if __name__ == '__main__':
    one, two = multiprocessing.Pipe()
    one.send(1)
    print(two.recv())
    queue = multiprocessing.Queue()
    process = multiprocessing.Process(target=queue.put, args=(2,))
    process.start()
    print(queue.get(timeout=60))
    process.join()
    print(asyncio.run(child()))
    with ProcessPoolExecutor(2) as pool:
        print(list(pool.map(twice, [1, 2])))
"""
# Its server is a process that makes a pipe of its own. A unix socket's path would be too long for the stand-in's folder.
PYTHON_MANAGER = """
import multiprocessing
if __name__ == '__main__':
    with multiprocessing.Manager() as manager:
        print(manager.dict(a=4)['a'])
"""


@pytest.mark.depsfree
def test_pythons_own_pipes_work_as_they_do_today(rig):
    program = rig.run(PYTHON_PIPES)
    assert program.said == ["1", "2", "3", "[2, 4]"], program.story()
    if WINDOWS:
        program = rig.run(PYTHON_MANAGER)
        assert program.said == ["4"], program.story()


@needs_java
def test_a_compile_error_is_english_on_a_german_pc(rig, monkeypatch):
    """The JDK has javac's messages in German, and its report is read by its English words. A German Windows makes the JVM
    German like these two flags, which come before the broker's own."""
    broken = {"Main.java": "public class Main {\n  public static void main(String[] a) {\n    fehlt();\n  }\n}\n"}
    german = ("-Duser.language=de", "-Duser.country=DE", *run.L.JAVA_FLAGS)
    monkeypatch.setattr(run.L, "JAVA_FLAGS", german)
    assert rig.run(broken, "java").end == {"ev": "compile_error", "file": "Main.java", "line": 3,
                                           "text": "cannot find symbol — symbol: method fehlt()"}
    monkeypatch.setattr(win_limits, "JAVA_FLAGS", tuple(flag for flag in win_limits.JAVA_FLAGS if "user." not in flag))
    assert rig.run(broken, "java").end["file"] == "", "the control: without them the report is not found"


@pytest.mark.depsfree
def test_the_last_values_of_a_program_arrive(rig):
    """What the page shows beside the program: the marked line while it runs and every module's last value."""
    program = rig.run("import time\nwert = 0\nwhile wert < 99:\n    wert += 1\n    time.sleep(0.01)\n")
    lines = [arguments[:2] for method, arguments in program.calls if method == "__line"]
    assert lines and all(file == "main.py" and 3 <= line <= 5 for file, line in lines), program.story()
    assert [arguments[2] for method, arguments in program.calls if method == "__vars"][-1] == {"wert": 99}


# ── breakpoints ────────────────────────────────────────────────────────────

PAUSES = {"__paused": lambda file, line, values: "continue"}


@pytest.mark.depsfree
def test_a_breakpoint_pauses_in_main_and_in_a_folder(rig):
    program = rig.run({"main.py": "from pkg import helfer\nwert = 1\nhelfer.zeig()\n",
                       "pkg/helfer.py": "def zeig():\n    x = 2\n    return x\n"},
                      breakpoints={"main.py": [2], "pkg/helfer.py": [3]}, answers=PAUSES)
    assert [arguments[:2] for method, arguments in program.calls if method == "__paused"] == [
        ["main.py", 2], ["pkg/helfer.py", 3]], program.story()


@pytest.mark.depsfree
def test_a_breakpoint_set_while_the_program_runs_reaches_it(rig):
    def sees(_name):
        return True if any(method == "__paused" for method, _ in program.calls) else None
    program = rig.start("import robot, time\nweiter = True\nprint('läuft')\nwhile weiter:\n    time.sleep(0.01)\n"
                        "    weiter = robot.sees('x') is None\n", answers={**PAUSES, "sees": sees})
    program.line("läuft")
    assert rig.ask({"ev": "breakpoints", "run_id": program.run_id, "lines": {"main.py": [5]}}) == {
        "ev": "breakpoints_set", "run_id": program.run_id, "applied": True}
    assert program.called("__paused")[:2] == ["main.py", 5]
    program.wait()


@pytest.mark.depsfree
def test_a_breakpoint_set_while_the_program_is_laid_down_reaches_it(rig, monkeypatch):
    """It runs already for whoever pressed „Start", and has no process yet."""
    begun, may_go, stage = threading.Event(), threading.Event(), product.Run._stage
    monkeypatch.setattr(product.Run, "_stage", lambda run: (begun.set(), may_go.wait(sandbox_rig.RUN_S), stage(run))[2])
    program = rig.start("wert = 1\nwert = 2\n", answers=PAUSES)
    assert begun.wait(sandbox_rig.RUN_S)
    applied = rig.ask({"ev": "breakpoints", "run_id": program.run_id, "lines": {"main.py": [2]}})["applied"]
    may_go.set()
    assert applied is True and program.wait().called("__paused")[:2] == ["main.py", 2], program.story()


@pytest.mark.depsfree
def test_a_program_that_does_not_read_its_breakpoints_holds_nobody(rig):
    """Its thread for them never runs while one call of C holds the interpreter, here until the test lets it go. Far more sets
    than the pipe takes are given meanwhile, each answered at once, and the last one is the one that counts, as soon as the
    program has read its way through what the pipe held."""
    def sees(_name):
        return True if any(method == "__paused" for method, _ in program.calls) else None
    program = rig.start("import itertools, mmap, os, time\nimport robot\n"
                        "with open('los', 'w+b') as datei:\n    datei.write(bytes(1))\n    datei.flush()\n"
                        "    los = mmap.mmap(datei.fileno(), 1)\n"
                        "print(os.path.abspath('los'))\nprint('rechnet')\n"
                        "next(filter(None, map(los.__getitem__, itertools.repeat(0))))\n"
                        "weiter = True\nwhile weiter:\n    time.sleep(0.01)\n    weiter = robot.sees('x') is None\n",
                        answers={**PAUSES, "sees": sees})
    program.line("rechnet")
    slowest = 0.0
    for number in range(40):
        asked = time.monotonic()
        lines = {"main.py": [12]} if number == 39 else {f"datei{n}.py": list(range(200)) for n in range(5)}
        assert rig.ask({"ev": "breakpoints", "run_id": program.run_id, "lines": lines})["applied"] is True
        slowest = max(slowest, time.monotonic() - asked)
    assert not [method for method, _ in program.calls if method == "sees"], "nothing held the interpreter"
    with open(program.said[0], "r+b") as file, mmap.mmap(file.fileno(), 1) as los:
        los[0] = 1
    assert program.called("__paused")[:2] == ["main.py", 12], program.story()
    program.wait()
    assert slowest < 5.0


@pytest.mark.depsfree
def test_the_programs_end_of_the_breakpoint_pipe_is_the_programs_alone(rig, monkeypatch):
    """With a copy of it here, a write to a program that is gone would wait for ever."""
    made, closed = [], []
    make, close = win_spawn.pipe_to_child, win_spawn.close_handle
    monkeypatch.setattr(win_spawn, "pipe_to_child", lambda: made.append(make()) or made[-1])
    monkeypatch.setattr(win_spawn, "close_handle", lambda handle: closed.append(handle) or close(handle))
    rig.run("print(1)\n")
    assert closed == [theirs for theirs, _ in made] and len(made) == 1 and all(ours.closed for _, ours in made)


@pytest.mark.depsfree
def test_a_line_the_pipe_takes_in_parts_arrives_whole():
    """An unbuffered file may take less than it is given and says so by its number alone."""
    class Sip:
        def __init__(self) -> None:
            self.got, self.closed = b"", threading.Event()

        def write(self, line) -> int:
            self.got += bytes(line[:3])
            return min(3, len(line))

        def close(self) -> None:
            self.closed.set()
    stream = Sip()
    writer = run._BreakpointWriter()
    writer.begin(stream)
    assert writer.give(b"0123456789\n") is True
    end = time.monotonic() + 30.0
    while len(stream.got) < 11 and time.monotonic() < end:
        time.sleep(0.005)
    writer.close()
    assert stream.closed.wait(30.0) and stream.got == b"0123456789\n" and writer.give(b"x\n") is False


@pytest.mark.depsfree
def test_breakpoints_nobody_can_read_are_not_said_to_be_set(rig):
    program = rig.start("import time\nprint('da')\ntime.sleep(60)\n")
    program.line("da")
    many = {f"datei{number}.py": list(range(400)) for number in range(8)}
    assert rig.ask({"ev": "breakpoints", "run_id": program.run_id, "lines": many})["applied"] is False
    rig.ask({"ev": "kill", "run_id": program.run_id})
    program.wait()
    assert rig.ask({"ev": "breakpoints", "run_id": program.run_id, "lines": {}})["applied"] is False


# ── an end by force ────────────────────────────────────────────────────────

STUBBORN = ("import os, signal, subprocess, sys, threading, time\n"
            "for number in range(1, 32):\n    try:\n        signal.signal(number, signal.SIG_IGN)\n"
            "    except (OSError, ValueError):\n        pass\n"
            "kind = subprocess.Popen([sys.executable, '-I', '-c', 'import time; time.sleep(600)'])\n"
            "threading.Thread(target=lambda: time.sleep(600)).start()\nprint('steht')\n"
            "while True:\n    try:\n        time.sleep(600)\n    except BaseException:\n        pass\n")


@pytest.mark.depsfree
def test_a_kill_ends_a_program_that_wants_to_stay(rig):
    program = rig.start(STUBBORN)
    program.line("steht")
    asked = time.monotonic()
    assert rig.ask({"ev": "kill", "run_id": program.run_id}) == {"ev": "killed", "run_id": program.run_id}
    assert time.monotonic() - asked < 2.0, "the robot side waits CODE_CONTROL_TIMEOUT_S for this answer"
    program.wait()
    assert program.end == {"ev": "exited", "code": -9} and rig.folder() == []


@pytest.mark.depsfree
def test_the_end_of_the_connection_that_started_it_ends_the_program(rig):
    program = rig.start(STUBBORN)
    program.line("steht")
    its_run = rig.broker._run
    program.conn.close()
    assert its_run.finished.wait(30.0) and rig.folder() == []
    program.close()


@pytest.mark.depsfree
def test_a_kill_while_the_files_are_written_starts_nothing(rig, monkeypatch):
    holds, goes_on = threading.Event(), threading.Event()
    renew = run_folder.renew

    def slowly(*how):
        holds.set()
        goes_on.wait(30.0)
        return renew(*how)
    monkeypatch.setattr(run_folder, "renew", slowly)
    program = rig.start("print('nie')\n")
    assert holds.wait(30.0)
    assert rig.ask({"ev": "kill", "run_id": program.run_id})["ev"] == "killed"
    goes_on.set()
    program.wait()
    assert [event for _, event in program.events] == [{"ev": "exited", "code": -9, "run_id": program.run_id}]


@pytest.mark.depsfree
def test_a_kill_while_the_compiler_is_being_started_ends_it(rig, monkeypatch):
    """It finds a job with nothing in it. A compiler that got in afterwards would hold the run for a minute; here it is a
    program that never ends. An error in ``start`` is one of the broker's thread, which nobody hears: what it did is asked."""
    spawn, did = win_spawn.spawn, []

    def start(argv, **options):
        did.append(rig.ask({"ev": "kill", "run_id": rig.broker._run.run_id}))      # ``program`` may not be there yet
        path = os.path.join(options["cwd"], "schlaf.py")
        Path(path).write_text("import time\ntime.sleep(600)\n", encoding="utf-8")
        did.append(spawn([product.Runtime(str(rig.runtime)).python, "-I", "-X", "utf8", "-u", path], **options))
        return did[-1]
    monkeypatch.setattr(win_spawn, "spawn", start)
    began = time.monotonic()
    program = rig.start("public class Main { }\n", "java")
    program.wait()
    [answer, compiler] = did
    assert answer == {"ev": "killed", "run_id": program.run_id} and compiler.returncode not in (None, 0)
    assert [event["ev"] for _, event in program.events] == ["started"] and rig.folder() == []
    assert time.monotonic() - began < run.L.COMPILE_TIMEOUT_S / 2


@needs_java
def test_a_kill_while_javac_runs_ends_it(rig):
    program = rig.start("public class Main { public static void main(String[] a) { } }\n", "java")
    program.until(lambda: program.events)                    # started; javac is next
    assert rig.ask({"ev": "kill", "run_id": program.run_id})["ev"] == "killed"
    program.wait()
    assert [event["ev"] for _, event in program.events] in (["started"], ["started", "exited"]) and rig.folder() == []


@pytest.mark.depsfree
def test_the_program_is_gone_when_a_kill_is_answered(rig):
    """The robot side goes on to the next thing then: javac's or a program's last write must not land in it."""
    program = rig.start(STUBBORN)
    program.line("steht")
    its_program = rig.broker._run._proc
    rig.ask({"ev": "kill", "run_id": program.run_id})
    assert its_program.returncode is not None
    program.wait()


@pytest.mark.depsfree
def test_a_stopp_that_comes_after_the_end_finds_nothing_and_says_nothing(rig):
    """It had looked before the run was over, and gets its turn after the job was closed."""
    program = rig.start("import time\nprint(1)\ntime.sleep(0.5)\n")
    program.line("1")
    its_run = rig.broker._run
    assert program.wait().end["code"] == 0 and its_run.finished.wait(30.0)
    its_run._kill(its_run._proc)


@pytest.mark.depsfree
def test_a_run_closes_its_job_when_nobody_asks_it_any_more(rig, monkeypatch, caplog):
    jobs, next_message = [], win_spawn.Job.next_message
    init = win_spawn.Job.__init__
    monkeypatch.setattr(win_spawn.Job, "__init__", lambda self, limits: jobs.append(self) or init(self, limits))
    monkeypatch.setattr(win_spawn.Job, "next_message", lambda self, seconds: (next_message(self, seconds), time.sleep(0.3))[0])
    program = rig.start("import time\nprint(1)\ntime.sleep(0.5)\n")
    program.line("1")
    its_run = rig.broker._run
    program.wait()
    assert its_run.finished.wait(30.0)
    [job] = jobs
    assert (job.closed if hasattr(job, "closed") else job.handle is None) and "watched no more" not in caplog.text


@pytest.mark.depsfree
def test_one_program_at_a_time(rig):
    program = rig.start("import time\nprint('da')\ntime.sleep(600)\n")
    program.line("da")
    assert [event["ev"] for _, event in rig.run("print('zweites')\n").events] == ["busy"]
    rig.ask({"ev": "kill", "run_id": program.run_id})
    program.wait()
    assert rig.run("print('drittes')\n").said == ["drittes"]


@pytest.mark.depsfree
def test_a_refused_start_takes_nothing_from_the_program_that_runs(rig):
    """Neither its breakpoints nor its „Stopp"."""
    program = rig.start("import time\nweiter = True\nprint('da')\nwhile weiter:\n    time.sleep(0.01)\n    weiter = weiter\n",
                        answers=PAUSES)
    program.line("da")
    assert [event["ev"] for _, event in rig.run("print('nie')\n", breakpoints={"main.py": [1]}).events] == ["busy"]
    assert rig.ask({"ev": "breakpoints", "run_id": program.run_id, "lines": {"main.py": [6]}})["applied"] is True
    assert program.called("__paused")[:2] == ["main.py", 6]
    rig.ask({"ev": "kill", "run_id": program.run_id})
    assert program.wait().end == {"ev": "exited", "code": -9}


@pytest.mark.depsfree
def test_a_stopp_does_not_wait_for_anybody_who_says_nothing(rig):
    """A pipe keeps no queue of clients. Every place is taken but the one that listens and the kill's own."""
    program = rig.start(STUBBORN)
    program.line("steht")
    silent = [rig.connect() for _ in range(product.CONTROL_CONNECTIONS - 3)]
    assert rig.ask({"ev": "kill", "run_id": program.run_id})["ev"] == "killed"
    program.wait()
    for conn in silent:
        conn.close()


@pytest.mark.depsfree
def test_a_pipe_whose_every_place_was_taken_is_served_again(rig):
    taken = [rig.connect() for _ in range(product.CONTROL_CONNECTIONS)]
    with pytest.raises(OSError):
        product.code_transport.connect(rig.address, 1.0)
    for conn in taken:
        conn.close()
    end = time.monotonic() + 30.0
    while True:                              # with the last of them the name itself is gone until the broker's next look
        try:
            rig.connect().close()
            break
        except OSError:                      # no name yet, or a place the broker has not taken back
            assert time.monotonic() < end
            time.sleep(0.01)
    assert rig.run("print('da')\n").said == ["da"]


@pytest.mark.depsfree
def test_the_first_reason_a_program_ends_for_is_the_one_told(rig):
    """A limit met while „Stopp" ends the program is no news, and neither is a second limit."""
    stopped = rig.start(STUBBORN)
    stopped.line("steht")
    its_run = rig.broker._run
    rig.ask({"ev": "kill", "run_id": stopped.run_id})
    its_run._end("memory", None)
    stopped.wait()
    assert stopped.end == {"ev": "exited", "code": -9}
    limited = rig.start(STUBBORN)
    limited.line("steht")
    rig.broker._run._end("killed", "eins")
    rig.broker._run._end("memory", "zwei")
    limited.wait()
    assert limited.end == {"ev": "exited", "code": -9, "kind": "killed"} and limited.said[-1] == "eins"


# ── the limits ─────────────────────────────────────────────────────────────

@pytest.mark.depsfree
def test_a_program_that_fills_the_folder_is_ended_and_told(rig):
    """It never closes the file: what a folder says of an open file's size is old on Windows."""
    program = rig.run("import time\nfile = open('voll.bin', 'wb', buffering=0)\nblock = b'x' * 2 ** 20\n"
                      "for _ in range(4096):\n    file.write(block)\n    time.sleep(0.002)\n")
    assert program.end == {"ev": "exited", "code": -9, "kind": "killed"}, program.story()
    assert program.said == [texts_de.FOLDER_DE.format(megabytes=64)] and rig.folder() == []


@pytest.mark.depsfree
def test_a_program_that_makes_files_without_end_is_ended(rig):
    """Empty ones: each takes its place on the disk."""
    program = rig.run("import itertools\nfor number in itertools.count():\n    open(f'{number}', 'x').close()\n")
    assert program.end == {"ev": "exited", "code": -9, "kind": "killed"} and rig.folder() == []


@pytest.mark.depsfree
def test_the_folder_is_measured_as_long_as_the_program_runs(rig):
    program = rig.run("import time\ntime.sleep(1.5)\nblock = b'x' * 2 ** 20\nwith open('spaet.bin', 'wb') as file:\n"
                      "    for _ in range(80):\n        file.write(block)\ntime.sleep(600)\n")
    assert program.said == [texts_de.FOLDER_DE.format(megabytes=64)], program.story()


@pytest.mark.depsfree
def test_no_program_starts_on_a_drive_that_is_all_but_full(rig, monkeypatch):
    monkeypatch.setattr(run_folder, "free_bytes", lambda folder: win_limits.FREE_FLOOR_BYTES - 1)
    program = rig.run("print('nie')\n")
    assert program.said == [texts_de.DRIVE_FULL_DE] and program.end == {"ev": "exited", "code": 1, "kind": "refused"}, program.story()


@pytest.mark.depsfree
def test_a_program_ends_when_the_drive_runs_full_beside_it(rig, monkeypatch):
    """Whoever takes it: the recorder beside it needs the rest."""
    left = [win_limits.FREE_FLOOR_BYTES * 3]
    monkeypatch.setattr(run_folder, "free_bytes", lambda folder: left[0])
    program = rig.start("import time\nprint('da')\ntime.sleep(600)\n")
    program.line("da")
    left[0] = win_limits.FREE_FLOOR_BYTES - 1
    program.wait()
    assert program.said == ["da", texts_de.DRIVE_FULL_DE], program.story()
    assert program.end == {"ev": "exited", "code": -9, "kind": "killed"}


@pytest.mark.depsfree
def test_a_programs_files_are_as_they_were_written(rig):
    """A line end of Windows would move every column of a compile error."""
    assert rig.run("a = 1\nprint(open(__file__, 'rb').read().count(b'\\r'))\n").said == ["0"]


@pytest.mark.depsfree
def test_a_program_may_write_almost_as_much_as_it_may(rig):
    assert rig.run("with open('viel.bin', 'wb') as file:\n    file.write(b'x' * 60 * 2 ** 20)\nprint('geht')\n"
                   "import time\ntime.sleep(1)\n").end == {"ev": "exited", "code": 0}


# ── what Windows cannot hold ───────────────────────────────────────────────

@pytest.mark.depsfree
@pytest.mark.parametrize("files, sentence", [
    ({"main.py": "", "Helfer.py": "", "helfer.py": ""}, texts_de.SAME_NAME_DE.format(one="Helfer.py", other="helfer.py")),
    ({"main.py": "", "Tiere/hund.py": "", "tiere/katze.py": ""}, texts_de.SAME_NAME_DE.format(one="Tiere", other="tiere")),
    ({"main.py": "", "aux.py": ""}, texts_de.RESERVED_NAME_DE.format(name="aux.py")),
    ({"main.py": "", "con/x.py": ""}, texts_de.RESERVED_NAME_DE.format(name="con")),
])
def test_names_windows_cannot_hold_are_refused_in_german(rig, files, sentence):
    program = rig.run(files)
    assert program.said == [sentence] and program.end == {"ev": "exited", "code": 1, "kind": "refused"}, program.story()


# ── what the robot side must send ──────────────────────────────────────────

@pytest.mark.depsfree
@pytest.mark.parametrize("pipe", [None, 7, "", "/run/edubotics/code/rpc.sock", "\\\\.\\pipe\\edubotics-rpc-1",
                                  "\\\\.\\pipe\\LOCAL\\edubotics-rpc-" + "0" * 32, "\\\\.\\pipe\\edubotics-rpc-" + "0" * 32 + "\n"])
def test_a_start_without_its_pipe_is_refused(rig, pipe):
    program = rig.start("print(1)\n", rpc_pipe=pipe)
    program.wait()
    assert program.end == {"ev": "refused", "reason": "rpc_pipe"}


@pytest.mark.depsfree
def test_a_start_the_supervisor_refuses_stays_refused(rig):
    assert rig.run({"main.txt": ""}).end["ev"] == "refused"


@pytest.mark.depsfree
def test_the_program_gets_these_names_and_no_other(rig):
    program = rig.run("import os\nprint(sorted(os.environ))\nprint('PATH' in os.environ)\n"
                      "print(os.environ['USERNAME'], os.environ['USERPROFILE'] == os.getcwd(), os.environ['PYTHONUTF8'])\n")
    names = {"CODE_RPC_SOCKET", "CODE_RUN_TOKEN", "SYSTEMROOT", "TEMP", "TMP", "LOCALAPPDATA", "PYTHONUTF8", "COMSPEC",
             "USERPROFILE", "USERNAME"}
    given = set(eval(program.said[0]))                      # noqa: S307 - our own program's list
    assert given - {"TMPDIR", "LC_CTYPE", "__CF_USER_TEXT_ENCODING"} == names, program.said
    assert program.said[-1] == "runner True 1", "no name and no folder of the student's own"


# ── the stand-in is the thing it stands for ────────────────────────────────

@pytest.mark.depsfree
def test_the_fake_wall_has_the_real_ones_shape():
    if WINDOWS:
        import importlib
        real = importlib.reload(win_spawn)
    else:
        real = win_spawn
    for name in ("spawn", "pipe_to_child", "close_handle"):
        fake = inspect.signature(getattr(fake_sandbox, name))
        assert list(fake.parameters) == list(inspect.signature(getattr(real, name)).parameters), name
    assert list(inspect.signature(fake_sandbox._Program.shared).parameters) == list(inspect.signature(real.Contained.shared).parameters)
    for name in ("__init__", "next_message", "standing", "terminate", "close"):
        assert list(inspect.signature(getattr(fake_sandbox.Job, name)).parameters) == list(
            inspect.signature(getattr(real.Job, name)).parameters), name


# What Windows would say and count, played; ``test_sandbox_windows.py`` makes the real thing.
played = pytest.mark.skipif(WINDOWS, reason="Windows counts for itself; test_sandbox_windows.py makes it")


@pytest.mark.depsfree
@played
@pytest.mark.parametrize("message, standing", [(win_spawn.ACTIVE_PROCESS_LIMIT, fake_sandbox.NOTHING_YET),
                                               (None, fake_sandbox.NOTHING_YET._replace(turned_away=1))], ids=["told", "never told"])
def test_one_process_too_many_ends_the_program_whether_windows_tells_of_it_or_not(rig, message, standing):
    """Microsoft promises the delivery of no such message. So the job is asked at every look; a message only makes it quicker."""
    program = rig.start("import time\nprint('da')\ntime.sleep(600)\n")
    program.line("da")
    met = time.monotonic()
    fake_sandbox.Job.made[-1].standing_now = standing
    if message is not None:
        fake_sandbox.Job.made[-1].messages.put(message)
    program.wait()
    assert program.end == {"ev": "exited", "code": -9, "kind": "killed"} and program.said == ["da", TOO_MANY]
    assert program.events[-1][0] - met < 2.0, "the package's bound"


@pytest.mark.depsfree
@played
@pytest.mark.parametrize("ends_with, end", [("pass", {"ev": "exited", "code": 0}), ("raise SystemExit(3)", {"ev": "exited", "code": 3}),
                                            ("import os; os._exit(3)", {"ev": "exited", "code": 3})])
def test_a_program_that_was_refused_memory_goes_on_and_ends_as_itself(rig, ends_with, end):
    """As in today's container (docs/decisions/D-20261224-caught-memory-error.md). Windows says of the job that it met its limit
    whatever became of it, and what the job held at most counts what was refused: neither says why a program ended."""
    program = rig.start(f"import time\nprint('da')\ntime.sleep(1.5)\nprint('weiter')\n{ends_with}\n")
    program.line("da")
    for message in (10, 6, 7, 4, 10):        # JOB_OBJECT_MSG_JOB_MEMORY_LIMIT among others
        fake_sandbox.Job.made[-1].messages.put(message)
    program.wait()
    assert program.said == ["da", "weiter"] and program.end == end, program.story()


def _ends_above(rig, monkeypatch, text: str, language: str) -> None:
    held = [win_limits.MEMORY_BYTES[language]]
    monkeypatch.setattr(fake_sandbox._Program, "shared", lambda self: held[0])
    program = rig.start(text, language)
    program.line("da")
    time.sleep(1.0)
    assert len(program.events) == 2, program.story()
    held[0] += 1
    met = time.monotonic()
    program.wait()
    assert program.end == {"ev": "exited", "code": -9, "kind": "memory"} and program.said == ["da"], program.story()
    assert program.events[-1][0] - met < 2.0


@pytest.mark.depsfree
@played
def test_shared_memory_is_bounded_at_the_languages_own(rig, monkeypatch):
    """No limit of the job counts it."""
    _ends_above(rig, monkeypatch, "import time\nprint('da')\ntime.sleep(600)\n", "python")


@needs_java
@played
def test_and_so_is_javas(rig, monkeypatch):
    _ends_above(rig, monkeypatch, "public class Main { public static void main(String[] a) throws Exception {"
                " System.out.println(\"da\"); Thread.sleep(600000); } }\n", "java")


@pytest.mark.depsfree
@played
def test_what_a_program_writes_where_nobody_can_count_it_is_bounded(rig, monkeypatch):
    """A file that is deleted while it is open has no name left to find it by. Two numbers together show it, and neither
    alone: what the program wrote, its printing included, and what the drive lost, to whomever."""
    free = [2 ** 40]
    monkeypatch.setattr(run_folder, "free_bytes", lambda folder: free[0])
    program = rig.start("import time\nprint('da')\ntime.sleep(600)\n")
    program.line("da")
    job, much = fake_sandbox.Job.made[-1], win_limits.HIDDEN_BYTES + 1
    job.standing_now = fake_sandbox.NOTHING_YET._replace(written=much)      # a program that prints for an hour
    time.sleep(1.0)
    job.standing_now, free[0] = fake_sandbox.NOTHING_YET, 2 ** 40 - much    # somebody else's download
    time.sleep(1.0)
    assert len(program.events) == 2, program.story()
    job.standing_now = fake_sandbox.NOTHING_YET._replace(written=much)
    program.wait()
    assert program.end == {"ev": "exited", "code": -9, "kind": "killed"}
    assert program.said == ["da", texts_de.FOLDER_DE.format(megabytes=64)]


@pytest.mark.depsfree
@played
@pytest.mark.parametrize("what", ["the job", "the drive", "the folder"])
def test_a_program_nobody_can_watch_any_more_is_ended(rig, monkeypatch, what):
    program = rig.start("import time\nprint('da')\ntime.sleep(600)\n")
    program.line("da")

    def fails(*_):
        raise OSError(31, "a device attached to the system is not functioning")
    if what == "the job":
        monkeypatch.setattr(fake_sandbox.Job.made[-1], "standing", fails)
    else:
        monkeypatch.setattr(run_folder, {"the drive": "free_bytes", "the folder": "bytes_below"}[what], fails)
    program.wait()
    assert program.end == {"ev": "exited", "code": -9, "kind": "killed"}, program.story()
    assert program.said == ["da", texts_de.UNWATCHED_DE]


@pytest.mark.depsfree
@played
def test_the_end_of_a_program_is_told_even_when_the_job_does_not_answer(rig, monkeypatch):
    def fails(_self):
        raise OSError(31, "a device attached to the system is not functioning")
    monkeypatch.setattr(product.Run, "_watch", lambda self: None)
    monkeypatch.setattr(fake_sandbox.Job, "standing", fails)
    assert rig.run("raise SystemExit(3)\n").end == {"ev": "exited", "code": 3}


@pytest.mark.depsfree
def test_a_limit_met_between_the_compiler_and_the_program_starts_no_program(rig, monkeypatch):
    """The job is empty in that moment, and the watcher had looked for the last time."""
    started = []
    spawn = win_spawn.spawn

    def compiles(argv, **options):
        started.append(argv[0])
        if len(started) > 1:
            return spawn(argv, **options)
        return spawn([product.Runtime(str(rig.runtime)).python, "-I", "-X", "utf8", "-u", _script(options["cwd"], "pass")],
                     **options)
    monkeypatch.setattr(win_spawn, "spawn", compiles)

    class Limited(product.Run):
        def _spawn_java(self):
            self._end("killed", "voll")
            return self._spawn([self._runtime.python, "-I", "-X", "utf8", "-u",
                                _script(self.run_dir, "import time; time.sleep(600)")], env={}, cwd=self.run_dir,
                               stdout=None, stderr=None)
    monkeypatch.setattr(product, "Run", Limited)
    began = time.monotonic()
    program = rig.run({"Main.java": "public class Main { }\n"}, "java")
    assert program.end == {"ev": "exited", "code": -9, "kind": "killed"} and program.said == ["voll"]
    assert time.monotonic() - began < 10.0


def _script(folder: str, text: str) -> str:
    path = os.path.join(folder, "skript.py")
    Path(path).write_text(text + "\n", encoding="utf-8")
    return path


@pytest.mark.depsfree
def test_a_compiler_that_met_a_limit_made_no_compile_error(rig, monkeypatch):
    """What it wrote as it died names a line of nobody's."""
    spawn = win_spawn.spawn

    def compiler(argv, **options):
        path = os.path.join(options["cwd"], "javac.py")
        Path(path).write_text("import time\nprint('Main.java:1: error: The system is out of resources.', flush=True)\n"
                              "time.sleep(600)\n", encoding="utf-8")
        started = spawn([product.Runtime(str(rig.runtime)).python, "-I", "-X", "utf8", "-u", path], **options)
        rig.broker._run._end("memory", None)
        return started
    monkeypatch.setattr(win_spawn, "spawn", compiler)
    program = rig.run("public class Main { }\n", "java")
    assert [event["ev"] for _, event in program.events] == ["started", "exited"], program.story()
    assert program.end == {"ev": "exited", "code": -9, "kind": "memory"}


@needs_java
def test_java_says_that_its_memory_is_full_though_the_look_at_the_fault_finds_none(rig):
    program = rig.run("public class Main {\n  static class Voll extends OutOfMemoryError {\n    @Override\n"
                      "    public StackTraceElement[] getStackTrace() { throw new OutOfMemoryError(); }\n  }\n"
                      "  public static void main(String[] a) { throw new Voll(); }\n}\n", "java")
    assert program.end == {"ev": "exited", "code": 1} and (program.report or {}).get("kind") == "memory", program.story()


@needs_java
def test_both_javas_are_started_within_their_bounds_and_the_job_with_the_languages_own(rig, monkeypatch):
    """Without its flags a JVM takes a quarter of the PC, meets the job's limit and dies without a word; without ``-g`` a
    breakpoint in Java knows no variable."""
    started, limits, spawn, init = [], [], win_spawn.spawn, win_spawn.Job.__init__
    monkeypatch.setattr(win_spawn, "spawn", lambda argv, **options: started.append(argv) or spawn(argv, **options))
    monkeypatch.setattr(win_spawn.Job, "__init__", lambda self, given: limits.append(given) or init(self, given))
    rig.run("public class Main { public static void main(String[] a) { } }\n", "java")
    rig.run("pass\n")
    javac, java, _python = started
    for flag in (*run.L.JAVA_FLAGS, "-XX:-UseThreadPriorities", "-Djava.awt.headless=true"):
        assert f"-J{flag}" in javac and flag in java[:java.index("-cp")], flag
    assert "-g" in javac
    assert [given.memory for given in limits] == [win_limits.MEMORY_BYTES["java"], win_limits.MEMORY_BYTES["python"]]


@pytest.mark.depsfree
def test_connections_nobody_can_take_are_told_once(rig, monkeypatch, caplog):
    listener = rig.broker._listener
    accept, refused = listener.accept, []

    def fails():
        if len(refused) < 3:
            refused.append(1)
            raise OSError(231, "All pipe instances are busy")
        return accept()
    monkeypatch.setattr(listener, "accept", fails)
    assert rig.run("print(1)\n").said == ["1"]          # the look that began before the patch may take it
    end = time.monotonic() + 30.0
    while len(refused) < 3:
        assert time.monotonic() < end
        time.sleep(0.01)
    assert rig.run("print(2)\n").said == ["2"] and caplog.text.count("All pipe instances are busy") == 1
