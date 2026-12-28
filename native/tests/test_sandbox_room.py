# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Press, and the program runs: nothing is tried before it, and nothing starts without the whole room (spec C, C6-03;
``docs/decisions/D-20261228-nothing-is-tried-before-a-program.md``). ``broker.main`` from the station's start to its end, each part of
the room taken away in turn, and what a pupil reads then. On Windows the broker is the one of ``test_sandbox_station.py``."""

from __future__ import annotations

import os
from pathlib import Path
import sys
import threading
import time
import types

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import fake_sandbox  # noqa: E402
import sandbox_rig  # noqa: E402
from sandbox_rig import WINDOWS, product  # noqa: E402

from edubotics_proc import channel  # noqa: E402
from edubotics_sandbox import run, run_folder, texts_de, win_spawn  # noqa: E402

RUNS = {"python": "print('läuft')\n", "java": "public class Main { public static void main(String[] a) { System.out.println(\"läuft\"); } }\n"}
LANGUAGES = ["python", pytest.param("java", marks=pytest.mark.skipif(not WINDOWS and sandbox_rig.java_home() is None, reason="no JDK 21 on this machine"))]


@pytest.fixture
def rig(monkeypatch, tmp_path):
    with sandbox_rig.rig(monkeypatch, tmp_path) as made:
        yield made


# ── ``main``, from the station's start to its end ──────────────────────────

class StartedBroker:
    """``broker.main`` on the stand-in: the station's end of the channel, and how it ended."""

    def __init__(self, rig, monkeypatch) -> None:
        self.station, end = channel.pair()
        number = os.dup(end.number)
        end.close()
        monkeypatch.setitem(sys.modules, "msvcrt", types.SimpleNamespace(
            SetErrorMode=lambda mode: 0, SEM_FAILCRITICALERRORS=1, SEM_NOGPFAULTERRORBOX=2, SEM_NOOPENFILEERRORBOX=0x8000))
        self.rig, self.address = rig, rig.address + "-main"
        monkeypatch.setenv(product.code_transport.CONTROL_PIPE_ENV, self.address)
        argv, self.code = ["--control", str(number), "--runtime", str(rig.runtime)], []
        self._thread = threading.Thread(target=lambda: self.code.append(product.main(argv)), daemon=True)
        self._thread.start()

    def program(self, text: str) -> sandbox_rig.Program:
        account = types.SimpleNamespace(container=self.rig.container, connect=lambda: product.code_transport.connect(self.address, 10.0))
        return sandbox_rig.Program(account, {"main.py": text})

    def ends(self) -> int:
        self._thread.join(sandbox_rig.RUN_S)
        assert self.code, "main does not come back"
        return self.code[0]


@pytest.fixture
def main(rig, monkeypatch):
    if WINDOWS:
        pytest.skip("test_sandbox_station.py starts the real process")
    made = []

    def start() -> StartedBroker:
        made.append(StartedBroker(rig, monkeypatch))
        return made[-1]
    yield start
    for broker in made:
        broker.station.close()
        broker.ends()


@pytest.mark.depsfree
def test_the_broker_starts_nothing_of_its_own_before_a_pupils_program(main):
    broker = main()
    assert broker.station.receive(60.0) == {"event": "ready"}
    assert fake_sandbox.Job.made == [], "a trial of ours is what a class waited for, beside a lesson up to a minute"
    assert broker.program("print('da')\n").wait().said == ["da"] and len(fake_sandbox.Job.made) == 1


@pytest.mark.depsfree
def test_a_dead_brokers_leftovers_are_gone_before_the_first_program(main, rig):
    (Path(rig.container.folder) / "von gestern.txt").write_text("x", encoding="utf-8")
    broker = main()
    broker.station.receive(60.0)
    assert broker.program("import os\nprint(os.path.exists('../von gestern.txt'))\n").wait().said == ["False"]


@pytest.mark.depsfree
def test_a_pc_that_gives_no_container_says_so_to_the_station_and_to_each_pupil(main, rig, monkeypatch):
    """The broker stays: without it the robot side says „bitte die Umgebung neu starten“, which helps nobody here."""
    def refuse():
        raise OSError(5, "CreateAppContainerProfile failed")
    with monkeypatch.context() as here:
        here.setattr(win_spawn, "open_container", refuse)
        broker = main()
        said = broker.station.receive(60.0)
        assert (said["event"], said["message"]) == ("unavailable", texts_de.NOT_SAFE_DE) and "CreateAppContainerProfile" in said["detail"]
        for _ in range(2):
            program = broker.program("print('nie')\n").wait()
            assert program.said == [texts_de.NOT_HERE_DE.format(language="Python")], program.story()
    assert fake_sandbox.Job.made == []
    assert broker.program("print('da')\n").wait().said == ["da"], "and as soon as Windows gives one, programs run"


@pytest.mark.depsfree
@pytest.mark.parametrize("ending", ["shutdown", "gone"])
def test_a_station_that_ends_ends_the_program_and_the_broker(main, ending):
    broker = main()
    broker.station.receive(60.0)
    program = broker.program("import time\nprint('da')\ntime.sleep(600)\n")
    program.line("da")
    pid = fake_sandbox.Job.made[-1].programs[-1].pid
    broker.station.send("shutdown") if ending == "shutdown" else broker.station.close()
    assert broker.ends() == 0
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)
    program.close()


# ── nothing starts without the room ────────────────────────────────────────

NOT_HERE = "not here"
MISSING = {
    "the container": (win_spawn, "open_container", OSError(5, "CreateAppContainerProfile failed"), NOT_HERE),
    "the job, or one limit of it": (win_spawn, "Job", OSError(50, "SetInformationJobObject(15) failed"), NOT_HERE),
    "Windows starts it not": (win_spawn, "spawn", OSError(1260, "CreateProcessW failed"), NOT_HERE),
    "Windows refuses it": (win_spawn, "spawn", PermissionError(5, "CreateProcessW failed"), NOT_HERE),
    "somebody holds the last one's file": (run_folder, "_move_away", PermissionError(5, "Access is denied"), texts_de.NOT_CLEAN_DE),
}


@pytest.mark.stack
@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("missing", MISSING)
def test_without_a_part_of_the_room_nothing_runs_and_a_pupil_reads_what_to_do(rig, monkeypatch, missing, language):
    owner, name, error, sentence = MISSING[missing]
    started, spawn = [], win_spawn.spawn

    def refuse(*_how, **_more):
        raise error
    rig.run("pass\n")
    if missing == "the container":           # else the room that was made at the last program's end is there already
        rig.broker.clean = False
    if missing == "somebody holds the last one's file":
        rig.broker.clean = False
    with monkeypatch.context() as here:
        here.setattr(win_spawn, "spawn", lambda *how, **more: (started.append(how), spawn(*how, **more))[1])
        here.setattr(owner, name, refuse)
        program = rig.run(RUNS[language], language)
    sentence = texts_de.NOT_HERE_DE.format(language=language.capitalize()) if sentence is NOT_HERE else sentence
    assert started == [] and program.said == [sentence], program.story()
    assert program.end == {"ev": "exited", "code": 1, "kind": "refused"} and program.calls == []
    assert rig.run(RUNS[language], language).said == ["läuft"], "and the next one runs once it is there again"


@pytest.mark.depsfree
@pytest.mark.skipif(WINDOWS, reason="test_sandbox_windows.py shuts the real folder")
@pytest.mark.parametrize("status, never_began", [(0xC0000022, True), (0xC0000135, True), (0xC0000142, True), (0xC000007B, True),
                                                 (0xC00000FD, False), (0xC0000005, False)])
def test_a_program_windows_could_not_load_is_told_from_one_that_crashed(rig, monkeypatch, status, never_began):
    """The first four are the loader's: the pupil's first line was never reached. A too deep recursion is his own."""
    wait = fake_sandbox._Program.wait
    monkeypatch.setattr(fake_sandbox._Program, "wait", lambda self, timeout=None: (wait(self, timeout), setattr(self, "returncode", status - 2 ** 32))[1]
                        or self.returncode)
    program = rig.run("pass\n")
    if never_began:
        assert program.said == [texts_de.NOT_HERE_DE.format(language="Python")] and program.end["kind"] == "refused", program.story()
    else:
        assert program.said == [] and program.end == {"ev": "exited", "code": status - 2 ** 32}, program.story()


@pytest.mark.stack
@pytest.mark.parametrize("wrote, file", [("", ""), ("Error: Failed to load C:\\app\\jdk\\bin\\server\\jvm.dll", ""),
                                         ("Main.java:3: Fehler: Unzulässiger Ausdrucksbeginn", "Main.java")])
def test_a_compiler_that_names_no_file_of_his_met_something_of_the_pcs(rig, monkeypatch, wrote, file, caplog):
    """What javac said on Windows with its folder shut, with one file of it shut (run 52284377286), and of a pupil's own mistake."""
    spawn = win_spawn.spawn

    def compiler(argv, **options):
        path = Path(options["cwd"], "javac.py")
        path.write_text(f"print({wrote!r})\nraise SystemExit(1)\n", encoding="utf-8")
        return spawn([product.Runtime(str(rig.runtime)).python, "-I", "-X", "utf8", "-u", str(path)], **options)
    monkeypatch.setattr(win_spawn, "spawn", compiler)
    program = rig.run(RUNS["java"], "java")
    if file:
        assert program.end == {"ev": "compile_error", "file": file, "line": 3, "text": "Unzulässiger Ausdrucksbeginn"}
    else:
        assert program.said == [texts_de.NOT_HERE_DE.format(language="Java")] and program.end["kind"] == "refused", program.story()
        assert "does not run on this PC" in caplog.text and repr(wrote)[1:-1] in caplog.text, "for the IT"


# ── and at once ────────────────────────────────────────────────────────────

@pytest.mark.depsfree
def test_started_is_said_before_the_folder_is_touched(rig, monkeypatch):
    """The robot side waits two seconds for the word, and says „bitte die Umgebung neu starten“ without it: a slow disk is no reason for that."""
    laid, goes_on, stage = threading.Event(), threading.Event(), product.Run._stage
    monkeypatch.setattr(product.Run, "_stage", lambda run: (laid.set(), goes_on.wait(sandbox_rig.RUN_S), stage(run))[2])
    program = rig.start("print('da')\n")
    assert laid.wait(sandbox_rig.RUN_S)
    try:
        program.until(lambda: program.events, 10.0)
        assert [event["ev"] for _, event in program.events] == ["started"]
    finally:
        goes_on.set()
    assert program.wait().said == ["da"] and [event["ev"] for _, event in program.events][-1] == "exited"


@pytest.mark.depsfree
def test_a_start_right_after_the_end_waits_for_nobodys_look(rig, monkeypatch):
    """Whoever looks at the disk beside a program sleeps between two looks: its end wakes him."""
    monkeypatch.setattr(run, "WATCH_EVERY_S", 30.0)
    rig.run("print('eins')\n")
    began = time.monotonic()
    assert rig.run("print('zwei')\n").said == ["zwei"] and time.monotonic() - began < 15.0


@pytest.mark.depsfree
def test_a_print_without_end_keeps_nobody_busy_with_reading_it(rig):
    """More than anybody is shown is read slowly, and the program waits with its next line: reading it at full speed took a processor beside
    the program's own, and everything else on a full PC stood still for a quarter of a second (run 52284377286)."""
    program = rig.start("import time\nend, lines = time.monotonic() + 2.0, 0\nwhile time.monotonic() < end:\n    print('x' * 200)\n    lines += 1\n"
                        "import robot\nrobot.log(lines)\n")
    lines = int(program.called("log")[0])
    program.wait()
    assert run.L.STDOUT_BURST_LINES < lines < 20_000, "at full speed it is hundreds of thousands"


@pytest.mark.depsfree
def test_a_program_that_prints_a_few_hundred_lines_at_once_waits_for_nobody(rig, monkeypatch):
    """The breath is taken behind lines nobody is shown, and only there."""
    monkeypatch.setattr(run, "DROP_PAUSE_S", 60.0)
    program = rig.run(f"for n in range({run.L.STDOUT_BURST_LINES}):\n    print(n)\n").wait(20.0)
    assert program.said == [str(n) for n in range(run.L.STDOUT_BURST_LINES)] and program.end == {"ev": "exited", "code": 0}


@pytest.mark.depsfree
def test_what_a_pupil_is_shown_of_a_print_without_end_is_whole_and_in_order(rig):
    program = rig.start("n = 0\nwhile True:\n    print(n)\n    n += 1\n")
    program.until(lambda: len(program.said) > run.L.STDOUT_BURST_LINES + 20)
    rig.ask({"ev": "kill", "run_id": program.run_id})
    shown, burst = program.wait().said, run.L.STDOUT_BURST_LINES
    assert shown[:burst] == [str(n) for n in range(burst)], "nothing is missing before he is told"
    later = [line for line in shown[burst:] if line != product.supervisor._STDOUT_DROP_NOTICE_DE]
    assert len(later) in (len(shown) - burst - 1, len(shown) - burst), "told once"
    numbers = [int(line) for line in later[:-1]]                # the last one may be cut by the „Stopp“
    assert numbers == sorted(set(numbers)) and all(line.isdigit() for line in later[:-1]), "whole lines, none twice, none out of its place"


@pytest.mark.depsfree
def test_what_the_last_one_left_is_deleted_beside_the_next_one(rig, monkeypatch):
    """„Stopp“ and „Start“ in one breath: a folder that takes its time to go lies out of reach by then."""
    clearing = sandbox_rig.Clearing(monkeypatch)
    try:
        first = rig.start("open('viel.txt', 'w').close()\nprint('eins')\n")
        first.until(lambda: first.events and first.events[-1][1]["ev"] == "exited")
        assert clearing.began.wait(sandbox_rig.RUN_S)
        second = rig.start("import os\nprint(os.listdir('..'))\n")
        second.until(lambda: second.said, 20.0)
        assert second.said[0].startswith("[") and "viel.txt" not in second.said[0], second.story()
    finally:
        clearing.may_end.set()
    first.close()
    second.wait()
