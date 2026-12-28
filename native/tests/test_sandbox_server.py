# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The robot tier's own code and the sandbox's broker, on each other (spec C, C6-03): ``CodeProgram`` drives a run,
``CodeRpcServer`` answers the program, and what the student reads is what it is today. On Windows both pipes and the wall
are real; elsewhere ``sandbox_rig`` stands in for them."""

from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import threading
import time

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import sandbox_rig  # noqa: E402  (it puts native/engine on the path)
import edubotics_sources  # noqa: E402

sys.path.insert(0, edubotics_sources.abspath(edubotics_sources.SERVER_PACKAGE_PARENT))
from sandbox_rig import WINDOWS, fake_sandbox, product  # noqa: E402

from edubotics_sandbox import texts_de, win_limits, win_spawn  # noqa: E402

pytestmark = pytest.mark.stack
needs_java = pytest.mark.skipif(not WINDOWS and sandbox_rig.java_home() is None, reason="no JDK 21 on this machine")


class Tier:
    """The part of the node a text program meets."""

    def __init__(self, rig, monkeypatch) -> None:
        from physical_ai_server.workflow import code_errors_de, code_program, code_rpc, code_transport
        from physical_ai_server.workflow.handlers.motion import WorkflowError
        from physical_ai_server.workflow.workflow_manager import WorkflowContext

        self.sentence, self.program_type, self.code_rpc = code_errors_de.sentence, code_program.CodeProgram, code_rpc
        self.deadline = code_program.CODE_STOP_DEADLINE_S
        self.WorkflowError, self.context_type = WorkflowError, WorkflowContext
        if not WINDOWS:                      # the same model of the driver, and the unix socket a real child can open
            monkeypatch.setattr(code_transport, "_winapi", rig.kernel.winapi)
            code_transport._api.cache_clear()
            monkeypatch.setattr(code_transport, "listen_for_run", fake_sandbox.listen_for_run)
        self.transport = code_transport
        monkeypatch.setenv(code_transport.PACKAGE_SID_ENV, rig.container.sid)
        monkeypatch.setenv(code_transport.CONTROL_PIPE_ENV, rig.address)
        self.server = code_rpc.CodeRpcServer.over_pipes()

    def context(self, log: list, language: str = "python"):
        made = self.context_type(publisher=lambda points: None, log=log.append, var_lock=threading.RLock(),
                                 claim_lock=threading.RLock())
        made.code_language = language
        return made

    def run(self, files, language: str = "python", stop=None):
        """What the student reads: the log's lines, and the German sentence of a fault or ``None``."""
        if isinstance(files, str):
            files = {"main.py" if language == "python" else "Main.java": files}
        log: list = []
        context = self.context(log, language)
        context.should_stop = (stop or threading.Event()).is_set
        self.program = self.program_type.from_payload(json.dumps({"language": language, "files": files}), "w1", self.server)
        try:
            self.program.execute(context, lambda *_: None)
        except self.WorkflowError as refused:
            return log, str(refused)
        return log, None


@pytest.fixture
def rig(monkeypatch, tmp_path):
    with sandbox_rig.rig(monkeypatch, tmp_path) as made:
        yield made


@pytest.fixture
def tier(rig, monkeypatch):
    made = Tier(rig, monkeypatch)
    yield made
    made.server.close()
    made.transport._api.cache_clear()


def test_a_program_counts_and_its_last_value_arrives(tier):
    log, fault = tier.run("import robot, time\nwert = 0\nprint('Größe')\nwhile wert < 99:\n    wert += 1\n"
                          "robot.log('fertig')\n")
    assert fault is None and any("Größe" in line for line in log) and any("fertig" in line for line in log), log
    assert [line for line in log if line.startswith("[VAR:wert=")][-1] == "[VAR:wert=99]", log


@needs_java
def test_a_java_program_too(tier):
    log, fault = tier.run("import edubotics.Robot;\npublic class Main {\n  public static void main(String[] a) {\n"
                          "    Robot.log(\"fertig\");\n    System.out.println(\"Größe\");\n  }\n}\n", "java")
    assert fault is None and any("Größe" in line for line in log) and any("fertig" in line for line in log), log


def test_a_fault_is_german_at_its_line(tier):
    log, fault = tier.run({"main.py": "import helfer\n", "helfer.py": "x = 1\ny = x / 0\n"})
    assert fault == tier.sentence("zero_division", file="helfer.py", line=2)
    assert "[TECHNIK] ZeroDivisionError: division by zero" in log


@needs_java
def test_a_compile_error_is_german_at_its_line(tier):
    log, fault = tier.run("public class Main {\n  public static void main(String[] a) {\n    fehlt();\n  }\n}\n", "java")
    assert fault == tier.sentence("compile", file="Main.java", line=3)
    assert "[TECHNIK] Symbol nicht gefunden — Symbol: Methode fehlt()" in log


def test_stopp_ends_a_program_that_wants_to_stay_within_the_deadline(tier, rig):
    """Rule §2's second condition, with the real broker at the other end."""
    stop = threading.Event()
    done: dict = {}

    def run():
        done["said"] = tier.run("import subprocess, sys\n"
                                "subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(600)'])\n"
                                "print('steht')\nwhile True:\n    pass\n", stop=stop)
        done["at"] = time.monotonic()
    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    end = time.monotonic() + sandbox_rig.RUN_S
    while rig.broker._run is None or rig.broker._run._proc is None:
        assert time.monotonic() < end
        time.sleep(0.01)
    time.sleep(0.5)
    asked = time.monotonic()
    stop.set()
    thread.join(sandbox_rig.RUN_S)
    assert done["said"][1] is None and done["at"] - asked < tier.deadline, (done, done.get("at", 0) - asked)
    assert rig.broker._run is None or rig.broker._run.finished.wait(30.0)
    assert rig.folder() == []


def test_a_start_right_after_the_last_program_runs(tier, rig, monkeypatch):
    """And never reads that somebody else is at it, nor, as the robot side says after two seconds without a word, that the
    environment has to be started again."""
    clearing = sandbox_rig.Clearing(monkeypatch)
    try:
        assert tier.run("print('erstes')\n") == (["erstes"], None) and clearing.began.wait(sandbox_rig.RUN_S)
        threading.Timer(3.0, clearing.may_end.set).start()
        assert tier.run("print('zweites')\n") == (["zweites"], None)
    finally:
        clearing.may_end.set()


def test_a_breakpoint_set_while_a_start_waits_pauses_the_program(tier, rig, monkeypatch):
    """Whatever the robot side says it says on a connection of its own; after its „start" there comes nothing the broker, which
    waits on that one, could lose."""
    from physical_ai_server.workflow import code_program

    said, heard, write, read_frame = [], [], code_program.write_frame, code_program.read_frame

    def hears(*asked, **more):
        frame = read_frame(*asked, **more)
        if frame is not None and frame["ev"] != "stderr":        # Windows' Python has a word there at every start
            heard.append(frame["ev"])
        return frame
    monkeypatch.setattr(code_program, "read_frame", hears)
    monkeypatch.setattr(code_program, "write_frame",
                        lambda conn, frame, *rest, **more: (said.append((conn, frame["ev"])), write(conn, frame, *rest, **more))[1])
    clearing = sandbox_rig.Clearing(monkeypatch)
    try:
        assert tier.run("print('erstes')\n") == (["erstes"], None) and clearing.began.wait(sandbox_rig.RUN_S)
        read: dict = {}
        heard.clear()
        second = threading.Thread(target=lambda: read.update(said=tier.run("wert = 1\nwert = 2\n")), daemon=True)
        second.start()
        end = time.monotonic() + sandbox_rig.RUN_S
        while heard != ["started"]:
            assert time.monotonic() < end, heard
            time.sleep(0.01)
        assert tier.program.set_breakpoints({"main.py:L2"}) is True
        clearing.may_end.set()
        second.join(sandbox_rig.RUN_S)
    finally:
        clearing.may_end.set()
    log, fault = read["said"]
    assert fault is None and "Haltepunkt erreicht: main.py:L2" in log, log
    assert [event for _, event in said] == ["start", "start", "breakpoints"] and len({id(conn) for conn, _ in said}) == 3
    assert heard == ["started", "breakpoints_set", "started", "exited"], "the second one changes nothing for it"


def test_without_a_broker_a_program_is_refused_as_today(tier, rig):
    rig.broker.shutdown()
    assert tier.run("print(1)\n")[1] == tier.sentence("runner_down")


def test_a_program_that_was_not_started_or_ended_at_a_limit_is_told_in_words(tier, rig, monkeypatch):
    """Never „mit einem Fehler abgebrochen (Code -9)" after the broker's own sentence."""
    monkeypatch.setattr(win_limits, "FREE_FLOOR_BYTES", 1 << 62)
    assert tier.run("print(1)\n") == ([texts_de.DRIVE_FULL_DE], "Das Programm wurde nicht gestartet.")
    rig.broker.off = {"python": "Heute nicht."}
    assert tier.run("print(1)\n") == (["Heute nicht."], "Das Programm wurde nicht gestartet.")
    rig.broker.off = {}
    monkeypatch.setattr(win_limits, "FREE_FLOOR_BYTES", 0)
    monkeypatch.setattr(win_limits, "FOLDER_BYTES", 1 << 20)
    log, fault = tier.run("import time\nopen('voll', 'wb').write(bytes(1 << 22))\ntime.sleep(60)\n")
    assert fault == "Programm wurde gestoppt." and log == [texts_de.FOLDER_DE.format(megabytes=1)]


# As in run 5 of 2026-12-24: the fault is on its way out, the debugger's callback is asked at a line of ``runpy`` and finds no
# memory either, and with that second fault the program's own line is lost.
NO_PLACE = """import sys, threading
exec(compile('''
real, left = threading.current_thread, [1]
def voll():
    asked = sys._getframe(1).f_locals.get('code')
    if left and asked is not None and 'runpy' in asked.co_filename:
        left.clear()
        raise MemoryError
    return real()
''', 'kein Projekt', 'exec'))
threading.current_thread = voll
raise MemoryError
"""


def test_a_full_program_reads_the_same_with_and_without_its_place(tier, rig):
    """The reason has to arrive, the place need not: the sentence names none, and nothing else shows one."""
    program = rig.run(NO_PLACE)
    assert program.report == {"kind": "memory", "file": "", "line": 0, "exc_type": "MemoryError", "name": "",
                              "detail_line": "MemoryError"}, program.story()
    reads = "Das Programm braucht zu viel Speicher und wurde beendet."
    for text in (NO_PLACE, "raise MemoryError\n"):
        log, fault = tier.run(text)
        assert fault == reads and [line for line in log if "MemoryError" in line] == ["[TECHNIK] MemoryError"], log


# What is left of an ended run: it opens the pipe it is given, greets with the token it had, and asks for something.
LEFT_OVER = """import json, os, struct, sys
def frame(number, method, *arguments):
    body = json.dumps({'id': number, 'm': method, 'a': arguments}).encode()
    return struct.pack('>I', len(body)) + body
address = os.environ['CODE_RPC_SOCKET']
if sys.platform == 'win32':
    pipe = open(address, 'r+b', buffering=0)
    write, read = pipe.write, pipe.read
else:
    import socket
    pipe = socket.socket(socket.AF_UNIX)
    pipe.connect(address)
    write, read = pipe.sendall, pipe.recv
print('opened')
try:
    write(frame(1, '__hello', sys.argv[1]))
    answer = read(4)
    if answer:
        print('greeted', read(struct.unpack('>I', answer)[0]).decode())
        write(frame(2, 'log', 'von gestern'))
        print('served', read(4) != b'')
    else:
        print('closed')
except OSError:
    print('closed')
"""


@pytest.mark.parametrize("whose", ["the ended run's", "its own"])
def test_a_program_that_outlived_its_run_gets_nothing_from_the_next(tier, rig, whose):
    """Every run of an account has the same descriptor, and a pipe's name can be listed: the token is the gate. What is
    left of an ended run is let go before any call is served; with the run's own token, the control, the same program is."""
    log: list = []
    old, new = tier.server.open_run(tier.context([])), tier.server.open_run(tier.context(log))
    tier.server.close_run(old)
    job = win_spawn.Job(win_limits.limits("python", os.cpu_count()))
    folder = os.path.join(rig.container.folder, "Temp")
    Path(folder, "rest.py").write_text(LEFT_OVER, encoding="utf-8")
    names = {"SYSTEMROOT": os.environ["SYSTEMROOT"], "TEMP": folder, "TMP": folder, "CODE_RPC_SOCKET": new.rpc_address,
             "LOCALAPPDATA": os.environ.get("LOCALAPPDATA", folder)}
    try:
        program = win_spawn.spawn(
            [product.Runtime(str(rig.runtime)).python, "-I", "-X", "utf8", "-u", os.path.join(folder, "rest.py"),
             (old if whose == "the ended run's" else new).token], container=rig.container, job=job, cwd=folder, env=names)
        out, err = program.communicate(60.0)
    finally:
        job.close()
        tier.server.close_run(new)
    said = out.decode().splitlines()
    if whose == "its own":
        assert said[0] == "opened" and said[-1] == "served True" and any("von gestern" in line for line in log), (said, err)
    else:
        assert said == ["opened", "closed"] and new.frames_decoded == 0 and log == [], (said, err)
