# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What only Windows can show of the sandbox (spec C, C6-03): what its limits do to Python and to the JVM, what a program
costs the robot's clock beside it, and who may read the app's folder. The program's life is ``test_sandbox_broker.py``'s,
what it cannot reach ``test_sandbox_escape_matrix.py``'s, the broker's own ``test_sandbox_station.py``'s."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import types

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import sandbox_rig  # noqa: E402
from sandbox_rig import product  # noqa: E402

from edubotics_proc import sandbox  # noqa: E402
from edubotics_sandbox import run, run_folder, self_test, texts_de, win_acl, win_limits, win_spawn  # noqa: E402

pytestmark = pytest.mark.windows


@pytest.fixture
def rig(monkeypatch, tmp_path):
    with sandbox_rig.rig(monkeypatch, tmp_path) as made:
        yield made


# ── memory ─────────────────────────────────────────────────────────────────

def test_a_python_program_that_takes_too_much_ends_in_its_own_memory_error(rig):
    program = rig.run("held = []\nwhile True:\n    held.append(bytearray(10 ** 7))\n")
    assert program.report and (program.report["kind"], program.report["file"]) == ("memory", "main.py"), program.story()
    assert (program.end["ev"], program.end["code"]) == ("exited", 1), program.story()


FILLS_ITSELF = {
    "large pieces": "held = []\nwhile True:\n    held.append(bytearray(2 * 10 ** 8))\n",
    "small lists": "held = []\nwhile True:\n    held.append([None] * 100)\n",
    "objects": "class X: pass\nheld = []\nwhile True:\n    held.append(X())\n",
    "in a function": "def fuelle():\n    held = []\n    while True:\n        held.append([None] * 100)\nfuelle()\n",
    "tuples": "held = ()\nwhile True:\n    held = (held,)\n",
    "a dictionary": "held, n = {}, 0\nwhile True:\n    n += 1\n    held[n] = str(n)\n",
    "a dictionary of lists": "held, n = {}, 0\nwhile True:\n    n += 1\n    held[n] = [n]\n",
    "with the robot": "import robot\nheld, n = {}, 0\nwhile True:\n    n += 1\n    held[n] = str(n)\n    if n % 200000 == 0:\n"
                      "        robot.log('x')\n",
}


# The last one five times: in run 51482940508 it ended without its reason, and one run of it says little.
@pytest.mark.parametrize("shape", [*FILLS_ITSELF, *["with the robot"] * 4])
def test_a_program_out_of_memory_never_ends_without_the_reason(rig, record_property, shape):
    """The small pieces leave no memory to report the fault with: the launcher lets go of a reserve first. The place comes along
    where there was memory to look it up, and then it is a whole one; without it the student reads the same sentence
    (``test_sandbox_server.py::test_a_full_program_reads_the_same_with_and_without_its_place``)."""
    program = rig.run(FILLS_ITSELF[shape])
    assert program.report and program.report["kind"] == "memory", program.story()
    file, line = program.report["file"], program.report["line"]
    assert (file, line) == ("", 0) or file == "main.py" and 1 <= line <= FILLS_ITSELF[shape].count("\n") + 1, program.story()
    record_property("place", f"{file}:{line}")
    assert program.end == {"ev": "exited", "code": 1}, program.story()


@pytest.mark.parametrize("held, adds", [("List<Object[]> held = new LinkedList<>()", "held.add(new Object[10])"),
                                        ("Map<Integer, String> held = new HashMap<>()", "held.put(held.size(), \"\" + held.size())")])
def test_nor_does_one_in_java(rig, held, adds):
    program = rig.run(f"import java.util.*;\npublic class Main {{\n  static final {held};\n  public static void main(String[] a) {{\n"
                      f"    while (true) {{ {adds}; }}\n  }}\n}}\n", "java")
    assert program.report and (program.report["kind"], program.end) == ("memory", {"ev": "exited", "code": 1}), program.story()


@pytest.mark.parametrize("then, report, code", [("print(len(bytearray(10 ** 7)))", "ok", 0), ("import sys; sys.exit(3)", "ok", 3),
                                                ("print(1 / 0)", "zero_division", 1), ("import os; os._exit(3)", None, 3)])
def test_a_program_that_was_refused_memory_and_does_without_goes_on(rig, then, report, code):
    """And what comes after it reads as itself."""
    program = rig.run(f"import time\ntry:\n    x = bytearray(10 ** 9)\nexcept MemoryError:\n    print('zu viel')\ntime.sleep(1.5)\n{then}\n")
    assert program.said[0] == "zu viel" and program.end == {"ev": "exited", "code": code}, program.story()
    assert (program.report or {}).get("kind") == report, program.story()


AT_THE_LIMIT = {
    "python": "import time\nheld, end, refused = [], time.monotonic() + 11, 0\nprint('da')\nwhile time.monotonic() < end:\n    try:\n"
              "        held.append(bytearray(10 ** 6))\n    except MemoryError:\n        refused += 1\nheld.clear()\nprint(refused > 0)\n",
    "java": "import java.util.*;\npublic class Main {\n  public static void main(String[] a) {\n    List<byte[]> held = new ArrayList<>();\n"
            "    long end = System.nanoTime() + 11_000_000_000L;\n    int refused = 0;\n    System.out.println(\"da\");\n"
            "    while (System.nanoTime() < end) {\n      try { held.add(new byte[1_000_000]); } catch (OutOfMemoryError e) { refused++; }\n"
            "    }\n    held.clear();\n    System.out.println(refused > 0 ? \"True\" : \"False\");\n  }\n}\n"}


@pytest.mark.parametrize("language", AT_THE_LIMIT)
def test_a_program_that_lives_at_its_limit_goes_on_and_the_robots_clock_stays(rig, record_property, language):
    """docs/decisions/D-20261224-caught-memory-error.md: as in today's container, and nobody pays for it."""
    program = rig.start(AT_THE_LIMIT[language], language)
    program.line("da")
    record_property("clock_late_ms", _clock_beside(program, 10.0))
    assert program.wait().said == ["da", "True"] and program.end == {"ev": "exited", "code": 0}, program.story()
    assert _clock_beside.p99 < sandbox_rig.CLOCK_BAR_MS


def test_a_java_program_that_takes_too_much_ends_in_its_own_error_and_leaves_no_crash_report(rig, monkeypatch,
                                                                                            record_property):
    left = []
    renew = run_folder.renew

    def look_first(folder, *how):
        left.extend(name for _, _, names in os.walk(folder) for name in names)
        return renew(folder, *how)
    monkeypatch.setattr(run_folder, "renew", look_first)
    program = rig.run("import java.util.*;\npublic class Main {\n  public static void main(String[] a) {\n"
                      "    List<byte[]> held = new ArrayList<>();\n"
                      "    while (true) { held.add(new byte[10_000_000]); }\n  }\n}\n", "java")
    record_property("files_left_by_the_jvm", str(left))
    assert program.report, program.story()
    assert (program.report["kind"], program.report["exc_type"]) == ("memory", "OutOfMemoryError"), program.story()
    assert program.end == {"ev": "exited", "code": 1}
    assert "Main.class" in left, left
    assert not [name for name in left if name.startswith("hs_err") or name.endswith((".mdmp", ".log"))], left


# ── processes ──────────────────────────────────────────────────────────────

def test_a_program_that_starts_too_many_is_refused_one_more(rig):
    """By Windows itself, and the program meets it as an error of its own, as in today's container."""
    program = rig.run("import subprocess, sys, time\nchildren = []\nwhile len(children) < 60:\n"
                      "    children.append(subprocess.Popen([sys.executable, '-I', '-c', 'import time; time.sleep(600)']))\n"
                      "time.sleep(600)\n")
    assert program.end == {"ev": "exited", "code": 1} and "WinError 1816" in program.report["detail_line"], program.story()


def test_a_program_that_crashes_shows_no_dialog_and_its_code(rig):
    started = time.monotonic()
    program = rig.run("import faulthandler\nfaulthandler._read_null()\n")      # ctypes would turn it into an OSError
    assert program.end == {"ev": "exited", "code": -1073741819}, program.story()          # 0xC0000005, access violation
    assert time.monotonic() - started < 30.0


# ── the disk ───────────────────────────────────────────────────────────────

def test_a_program_may_write_a_lot(rig):
    program = rig.run("import time\nwith open('viel.bin', 'wb') as file:\n    file.write(bytes(200 * 2 ** 20))\ntime.sleep(1)\nprint('geht')\n")
    assert program.said == ["geht"] and program.end == {"ev": "exited", "code": 0}, program.story()


def test_a_program_that_never_stops_writing_is_ended_though_its_file_has_no_name(rig, record_property):
    program = rig.start("import os, time\n"
                        "file = os.open('weg.bin', os.O_RDWR | os.O_CREAT | os.O_BINARY | os.O_TEMPORARY)\nos.unlink('weg.bin')\n"
                        "print(os.path.exists('weg.bin'))\nblock = b'x' * 2 ** 20\n"
                        "for number in range(4096):\n    os.write(file, block)\n    time.sleep(0.002)\nprint('alles')\n")
    program.wait()
    record_property("told", str(program.said))
    assert program.end == {"ev": "exited", "code": -9, "kind": "killed"}, program.story()
    assert program.said == ["False", texts_de.WRITTEN_DE.format(megabytes=256)], "it was hidden while it grew"


# ── the processors, and the robot's clock ──────────────────────────────────

BUSY = ("import os, subprocess, sys\n"
        "code = ('import ctypes, sys, time\\n'\n"
        "        'k = ctypes.WinDLL(\"kernel32\")\\nk.GetCurrentThread.restype = ctypes.c_void_p\\n'\n"
        "        'k.SetThreadPriority(ctypes.c_void_p(k.GetCurrentThread()), {place})\\n'\n"
        "        'end = time.time() + {seconds}\\nwhile time.time() < end: pass\\nprint(time.process_time())')\n"
        "print('da')\n"
        "children = [subprocess.Popen([sys.executable, '-I', '-c', code], stdout=subprocess.PIPE, text=True)\n"
        "            for _ in range(os.cpu_count())]\n"
        "print(sum(float(child.communicate()[0]) for child in children))\n")
BUSY_JAVA = """import java.util.stream.IntStream; public class Main {
  public static void main(String[] args) throws Exception {
    System.out.println("da");
    long end = System.nanoTime() + SECONDS * 1_000_000_000L;
    Thread[] all = IntStream.range(0, 4 * Runtime.getRuntime().availableProcessors() + 4).mapToObj(n -> new Thread(() -> {
      while (System.nanoTime() < end) { }
    })).toArray(Thread[]::new);
    for (Thread one : all) { one.setPriority(Thread.MAX_PRIORITY); one.start(); }
    for (Thread one : all) { one.join(); }
  }
}
"""


def _clock_beside(program, seconds: float) -> str:
    program.line("da")
    time.sleep(1.0)                          # everything it starts is up
    late = sandbox_rig.lateness_ms(seconds - 2.0)
    _clock_beside.p99 = late[int(len(late) * 0.99)]
    return f"p99 {_clock_beside.p99:.2f}, max {late[-1]:.2f}, {len(late)} beats"


def test_a_program_that_uses_every_processor_gets_one_and_the_robots_clock_stays(rig, record_property):
    """As many busy processes as the PC has processors, in the student's job; beside it a clock of the engine's kind."""
    program = rig.start(BUSY.format(seconds=10.0, place=0))
    record_property("clock_late_ms", _clock_beside(program, 10.0))
    used = float(program.wait().said[-1]) / 10.0
    record_property("processors_used", round(used, 2))
    assert 0.5 * win_limits.CPUS < used < 1.25 * win_limits.CPUS, "of all the processors there are, and it did want them"
    assert _clock_beside.p99 < sandbox_rig.CLOCK_BAR_MS


def test_a_java_lesson_that_asks_for_the_highest_priority_does_not_get_it(rig, record_property):
    """``Thread.setPriority`` does nothing in today's container. On Windows it would, up to a normal thread of the engine's
    (``win_limits.JAVA_FLAGS``)."""
    program = rig.start(BUSY_JAVA.replace("SECONDS", "10"), "java")
    began = program.line("da")
    record_property("clock_late_ms", _clock_beside(program, 10.0))
    assert program.wait().end == {"ev": "exited", "code": 0} and program.events[-1][0] - began >= 9.9, program.story()
    assert _clock_beside.p99 < sandbox_rig.CLOCK_BAR_MS


@pytest.mark.parametrize("engine", [0, 2, 15])
def test_measure_the_robots_clock_beside_threads_that_raised_themselves(rig, record_property, engine):
    """A job fixes the class of a process, not a thread's place in it: a program may take TIME_CRITICAL, 15, which stands above
    a normal thread of the engine's. Measured against the engine's clock at normal, at HIGHEST and at TIME_CRITICAL: what the
    engine's side would need (report.md); the program's share of the processors stays what it is."""
    import ctypes
    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.GetCurrentThread.restype = ctypes.c_void_p
    me = ctypes.c_void_p(kernel32.GetCurrentThread())
    program = rig.start(BUSY.format(seconds=10.0, place=15))
    try:
        assert kernel32.SetThreadPriority(me, engine)
        record_property(f"clock_late_ms_engine_at_{engine}", _clock_beside(program, 10.0))
    finally:
        kernel32.SetThreadPriority(me, 0)
    record_property("processors_used", round(float(program.wait().said[-1]) / 10.0, 2))


# ── a user's name ──────────────────────────────────────────────────────────

def test_the_stage_is_whole(rig):
    """The products of ``stage_sandbox.py`` as it is, its changed Java launchers included, ran once where they were made."""
    assert sandbox_rig.STAGE_SAID == []


def test_measure_what_javas_launchers_ask_of_windows_in_utf8(record_property):
    """Their conversion of the command line (jdk21u ``main.c``) names three flags that Microsoft's page allows for no UTF-8.
    When the two tests beside this one are red, this says whether that is why."""
    import ctypes
    kernel32, flags = ctypes.WinDLL("kernel32", use_last_error=True), 0x400 | 0x200 | 0x40
    for page in (0, 65001):
        size = kernel32.WideCharToMultiByte(page, flags, "Ayşe Łukasz", -1, None, 0, None, None)
        record_property(f"code_page_{page}", f"{size} bytes, error {ctypes.get_last_error() if not size else 0}")


def test_a_users_name_outside_the_code_page_runs_both_languages(rig, monkeypatch):
    """„Ayşe", „Łukasz", „Жанна" on a German PC: in the app's folder (a per-user install) and in the run's folder (every
    install), for javac, java and Python, a project with a folder and a compile error at its line."""
    odd = Path(os.environ["LOCALAPPDATA"], "Ayşe Łukasz Жанна")
    token = run.secrets.token_hex
    monkeypatch.setattr(run, "secrets", types.SimpleNamespace(token_hex=lambda count: "Łukasz-" + token(count)))
    try:
        shutil.copytree(rig.runtime, odd)
        win_acl.grant_runtime(odd)
        rig.broker.runtime = product.Runtime(str(odd))
        assert self_test.judge(rig.broker) == {}
        java = {"Main.java": "public class Main {\n  public static void main(String[] a) throws Exception {\n"
                             "    System.out.println(tiere.Hund.name() + java.nio.file.Files.exists(\n"
                             "        java.nio.file.Files.createTempFile(\"ş\", \".txt\")));\n  }\n}\n",
                "tiere/Hund.java": "package tiere;\npublic class Hund { public static String name() { return \"Bello ş\"; } }\n"}
        program = rig.run(java, "java")
        assert program.said == ["Bello ştrue"], program.story()
        program = rig.run({**java, "tiere/Hund.java": "package tiere;\npublic class Hund {\n  fehlt x;\n}\n"}, "java")
        assert (program.end["file"], program.end["line"]) == ("tiere/Hund.java", 3), program.story()
        program = rig.run({"main.py": "from pkg import helfer\nprint(helfer.name())\n",
                           "pkg/helfer.py": "def name():\n    return open(__file__, encoding='utf-8').read()[:3]\n"},
                          breakpoints={"pkg/helfer.py": [2]}, answers={"__paused": lambda *_: "continue"})
        assert program.said == ["def"] and program.called("__paused")[:2] == ["pkg/helfer.py", 2], program.story()
    finally:
        shutil.rmtree(odd, ignore_errors=True)


# ── who may read the app's folder ──────────────────────────────────────────

def test_a_program_can_read_every_file_of_the_runtime(rig):
    """From inside, each opened as a program would: whatever keeps one shut, an access list or a scanner."""
    program = rig.run("import os, sys\nseen = 0\nfor place, _, files in os.walk(os.path.dirname(sys.prefix)):\n"
                      "    for name in files:\n        seen += 1\n        try:\n"
                      "            open(os.path.join(place, name), 'rb').close()\n        except OSError as error:\n"
                      "            print(os.path.join(place, name), error.winerror)\nprint(seen)\n")
    files = sum(path.is_file() for path in rig.runtime.rglob("*"))
    assert program.said == [str(files)], program.story()[-3000:]


def _access(path) -> str:
    """What icacls says, whose letters are the console's."""
    return subprocess.run(["icacls", str(path)], capture_output=True, text=True, errors="replace", check=True, timeout=60).stdout


def test_the_folder_names_the_container_once_and_everything_in_it_inherits(rig):
    win_acl.grant_runtime(rig.runtime)       # a second time, as an installation of the same version once more
    names = (rig.container.sid.lower(), sandbox.CONTAINER_NAME.lower())
    for path in (rig.runtime, rig.runtime / "python" / "Lib" / "os.py", rig.runtime / "jdk" / "bin" / "java.exe"):
        said = _access(path)
        entries = [line for line in said.lower().splitlines() if any(name in line for name in names)]
        assert len(entries) == 1 and entries[0].rstrip().endswith("(rx)"), said


def test_the_runners_own_java_works_in_the_container(rig):
    """``SmokeMain``, which the build ran outside."""
    runtime = product.Runtime(str(rig.runtime))
    folder = os.path.join(rig.container.folder, "Temp")
    job = win_spawn.Job(win_limits.limits("java", os.cpu_count()))
    names = {"SYSTEMROOT": os.environ["SYSTEMROOT"], "TEMP": folder, "TMP": folder, "LOCALAPPDATA": os.environ["LOCALAPPDATA"]}
    try:
        program = win_spawn.spawn([runtime.java_program("java"), *run.L.JAVA_FLAGS, *win_limits.java_flags(folder), "-cp",
                                   runtime.java_library, "edubotics.SmokeMain"], container=rig.container, job=job, cwd=folder,
                                  env=names, stderr_to_stdout=True)
        said = program.communicate(120.0)[0].decode("utf-8", "replace")
    finally:
        job.close()
    assert program.returncode == 0 and "JAVA SMOKE OK" in said, said


# ── measured, not judged ───────────────────────────────────────────

def _seconds(program) -> dict:
    assert program.said, program.story()
    began = program.started_at
    return {"started": round(program.events[0][0] - began, 2),
            "first_line": round(next(at for at, event in program.events if event["ev"] == "stdout") - began, 2),
            "end": round(program.events[-1][0] - began, 2)}


STARTS = {"python": "import robot\nrobot.log('x')\nprint('da')\n",
          "java": "import edubotics.Robot;\npublic class Main {\n  public static void main(String[] a) {\n"
                  "    Robot.log(\"x\");\n    System.out.println(\"da\");\n  }\n}\n"}


@pytest.mark.parametrize("cpus", [1.0, 0.4, 0.2])
def test_measure_how_long_a_start_takes(rig, monkeypatch, record_property, cpus):
    """The product's share, a tenth of this machine, and a tenth of a two-processor laptop."""
    monkeypatch.setattr(win_limits, "CPUS", cpus)
    for language, text in STARTS.items():
        record_property(f"{language}_{cpus}", json.dumps([_seconds(rig.run(text, language)) for _ in range(3)]))


def test_measure_what_a_class_archive_saves(rig, record_property):
    """It costs 25 MB of the app; on a workstation it saved 7 ms of a start."""
    java = Path(product.Runtime(str(rig.runtime)).java_program("java"))
    subprocess.run([str(java), "-Xshare:dump"], check=True, capture_output=True, timeout=300)
    archives = list(java.parent.rglob("classes*.jsa"))
    try:
        record_property("archive_bytes", sum(path.stat().st_size for path in archives))
        record_property("java_with_archive", json.dumps([_seconds(rig.run(STARTS["java"], "java")) for _ in range(3)]))
    finally:
        for path in archives:
            path.chmod(0o600)                # the JVM writes it read-only, and Windows then deletes it for nobody
            path.unlink()


# What teachers are told is different from today's container: a line of a program for each row, and what it says.
TOLD_TO_TEACHERS = {
    "a CSV file without newline=''": (
        "import csv\nwith open('m.csv', 'w') as f:\n    csv.writer(f).writerows([[1, 2], [3, 4]])\nprint(list(csv.reader(open('m.csv'))))",
        "[['1', '2'], [], ['3', '4'], []]"),
    "a time in a file's name": ("open('messung 10:15:30.txt', 'w')", "OSError 22"),
    "one colon in it": ("open('messung 10:15.txt', 'w').close()\nprint(os.listdir())", "['main.py', 'messung 10']"),
    "a question mark in it": ("open('was?.txt', 'w')", "OSError 22"),
    "deleting an open file": ("f = open('a.txt', 'w')\nos.remove('a.txt')", "PermissionError 13"),
    "renaming onto a file": ("open('a', 'w').close()\nopen('b', 'w').close()\nos.rename('a', 'b')", "FileExistsError 17"),
    "replacing it": ("open('a', 'w').close()\nopen('b', 'w').close()\nos.replace('a', 'b')\nprint(os.listdir())", "['b', 'main.py']"),
    "a day without its zero": ("print(datetime.date(2026, 3, 5).strftime('%-d.%-m.'))", "ValueError None"),
    "a time before 1970": ("print(datetime.datetime(1965, 5, 3).timestamp())", "OSError 22"),
    "a queue between processes": ("import multiprocessing\nmultiprocessing.Queue()", "PermissionError 13"),
    "a pool of processes": ("import multiprocessing\nmultiprocessing.Pool(2)", "PermissionError 13"),
    "asyncio's own processes": ("import asyncio, sys\nasyncio.run(asyncio.create_subprocess_exec(sys.executable, '-c', '', stdout=-1))",
                                "PermissionError 13"),
    "threads instead of them": ("from concurrent.futures import ThreadPoolExecutor\nwith ThreadPoolExecutor(2) as pool:\n"
                                "    print(list(pool.map(abs, [-1, -2])))", "[1, 2]"),
    "counting days before 1970": ("print((datetime.date(2026, 12, 24) - datetime.date(1965, 5, 3)).days)", "22515"),
    "a command of Linux": ("subprocess.run(['ls'])", "FileNotFoundError 2"),
    "a function without a name in a process": (
        "import multiprocessing\nmultiprocessing.Process(target=lambda: None).start()", "PicklingError None"),
    "names that differ in case": ("open('Daten.txt', 'w').close()\nopen('daten.txt', 'w').close()\nprint(os.listdir())",
                                  "['Daten.txt', 'main.py']"),
    "a temporary file opened twice": ("with tempfile.NamedTemporaryFile('w') as f:\n    open(f.name)", "PermissionError 13"),
    "modules that are gone": ("for name in ('imghdr', 'telnetlib', 'cgi', 'crypt', 'curses'):\n    try:\n        importlib.import_module(name)\n"
                              "    except ImportError:\n        print(name)", "imghdr\ntelnetlib\ncgi\ncrypt\ncurses"),
    "German numbers": ("locale.setlocale(locale.LC_ALL, 'de_DE.UTF-8')\nprint(locale.format_string('%.2f', 1234.5, True))", "1.234,50"),
    "many threads": ("ts = [threading.Thread(target=time.sleep, args=(0.3,)) for _ in range(60)]\n[t.start() for t in ts]\nprint(len(ts))", "60"),
}


def test_what_teachers_are_told_of_java_is_so(rig):
    program = rig.run("""import java.io.*; import java.nio.file.*; import java.util.concurrent.Callable; public class Main {
  static void ask(Callable<Object> what) {
    try { System.out.println(what.call()); } catch (Exception e) { System.out.println(e.getClass().getSimpleName()); }
  }
  public static void main(String[] args) throws Exception {
    try (FileOutputStream open = new FileOutputStream("a.txt")) { ask(() -> new File("a.txt").delete()); }
    ask(() -> new File("a.txt").delete());
    ask(() -> Path.of("10:15.txt"));
    ask(() -> Path.of(".").toRealPath());
    ask(() -> File.createTempFile("abc", null));
    ask(() -> Files.exists(Files.createTempFile("abc", null)));
  }
}
""", "java")
    assert program.said == ["false", "true", "InvalidPathException", "AccessDeniedException", "IOException", "true"], program.story()


def test_what_teachers_are_told_is_so(rig):
    """A row that Windows answers otherwise is a wrong line on the teachers' page."""
    around = ("import datetime, importlib, locale, os, subprocess, tempfile, threading, time\ntry:\n    exec({!r}, globals())\n"
              "except Exception as error:\n    print(type(error).__name__, getattr(error, 'errno', None))\n")
    said = {row: "\n".join(rig.run(around.format(line)).said) for row, (line, _) in TOLD_TO_TEACHERS.items()}
    assert said == {row: expected for row, (_, expected) in TOLD_TO_TEACHERS.items()}
