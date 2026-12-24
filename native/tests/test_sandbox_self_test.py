# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What the broker finds out before it serves anybody (spec C, C6-03, „The fallback is a runtime rule"): that the wall stands,
and which of the two languages runs, each judged for itself; and what the teacher and the student read about it."""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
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
import edubotics_sandbox  # noqa: E402
from edubotics_sandbox import self_test, texts_de, win_spawn  # noqa: E402

needs_java = pytest.mark.skipif(not WINDOWS and sandbox_rig.java_home() is None, reason="no JDK 21 on this machine")
REAL_OUTSIDE = self_test.Outside               # the rig puts the stand-in's in its place, where there is no wall
F = self_test.Failure


@pytest.fixture
def rig(monkeypatch, tmp_path):
    with sandbox_rig.rig(monkeypatch, tmp_path) as made:
        yield made


def _kinds(failures: dict) -> dict:
    return {language: failure.kind for language, failure in failures.items()}


# ── the two languages ──────────────────────────────────────────────────────

@pytest.mark.stack
@needs_java
@pytest.mark.parametrize("language", ["python", "java"])
def test_each_language_runs_and_leaves_nothing(rig, language):
    assert self_test.judge(rig.broker, (language,)) == {}
    assert rig.broker._run.run_id == f"self-test-{language}" and rig.folder() == []


@pytest.mark.depsfree
def test_the_robots_pipe_is_found_however_often_programs_follow_each_other(rig, monkeypatch):
    """Windows drops the folder a container's pipes lie in with the container's last token, and a pipe that was made in it is
    lost: each trial made its pipe beside the last one's program, so on Windows Java was off on every PC (run 51463300540),
    and students' programs that were started at once found no robot 10 times of 16 (run 51470047706)."""
    if not WINDOWS and sandbox_rig.java_home() is None:
        monkeypatch.setattr(self_test, "LANGUAGES", ("python",))
    broker = product.Broker(rig.container, rig.broker.runtime, rig.address + "-2")
    for _ in range(8 if WINDOWS else 3):
        assert broker.make_ready() == {}


@pytest.mark.depsfree
def test_a_trial_that_was_never_started_says_so(rig, monkeypatch):
    """„exited 1" with nothing beside it stood for no start, for no robot and for the program's own end alike."""
    def refused(*_how, **_more):
        raise OSError(5, "CreateProcessW failed")
    monkeypatch.setattr(win_spawn, "spawn", refused)
    failure = self_test.judge(rig.broker, ("python",))["python"]
    assert failure.kind == "broken" and "CreateProcessW failed" in failure.detail, failure


@pytest.mark.depsfree
def test_the_folder_of_the_pipes_is_held_before_the_first_pipe_and_once(rig, monkeypatch):
    order: list = []
    real, listen = win_spawn.HeldFolder, product.code_transport.listen_for_run
    monkeypatch.setattr(win_spawn, "HeldFolder", lambda *how: order.append(how) or real(*how))
    monkeypatch.setattr(product.code_transport, "listen_for_run", lambda *how: order.append("a pipe") or listen(*how))
    broker = product.Broker(rig.container, rig.broker.runtime, rig.address + "-2")
    broker.make_ready()
    broker.make_ready()
    assert order[:2] == [(rig.container, broker.runtime.python), "a pipe"] and set(order[2:]) == {"a pipe"}


@pytest.mark.depsfree
def test_a_folder_that_cannot_be_held_ends_no_broker_and_is_tried_again(rig, monkeypatch, caplog):
    """The trials say what does not run; that the folder is not held explains a program that finds no robot."""
    monkeypatch.setattr(self_test, "LANGUAGES", ("python",))
    tried: list = []

    def refused(*how):
        tried.append(how)
        raise OSError(1450, "Insufficient system resources")
    real = win_spawn.HeldFolder
    monkeypatch.setattr(win_spawn, "HeldFolder", refused)
    broker = product.Broker(rig.container, rig.broker.runtime, rig.address + "-2")
    assert broker.make_ready() == {} and len(tried) == 1 and "Insufficient system resources" in caplog.text
    monkeypatch.setattr(win_spawn, "HeldFolder", real)
    broker._run = None
    assert broker.make_ready() == {} and broker.make_ready() == {}


@pytest.mark.depsfree
@pytest.mark.parametrize("program", ["raise SystemExit(3)\n", "print('noch etwas')\n"])
def test_a_trial_asks_for_the_end_and_for_nothing_but_its_words(rig, monkeypatch, program):
    files = self_test.files
    monkeypatch.setattr(self_test, "files", lambda language, outside: {
        "main.py": files(language, outside)["main.py"] + program})
    failures = self_test.judge(rig.broker, ("python",))
    assert _kinds(failures) == {"python": "broken"} and failures["python"].detail.startswith("ended ["), failures


@pytest.mark.depsfree
@pytest.mark.parametrize("program", ["import robot\nrobot.log('bereit')\nprint('Gr\\ufffd\\ufffde')\n", "print('Größe')\n"])
def test_a_trial_asks_for_the_umlaut_and_for_the_robot(rig, monkeypatch, program):
    monkeypatch.setattr(self_test, "files", lambda language, outside: {"main.py": program})
    assert _kinds(self_test.judge(rig.broker, ("python",))) == {"python": "broken"}


@pytest.mark.depsfree
def test_a_trial_that_hangs_is_ended_and_called_slow(rig, monkeypatch):
    monkeypatch.setattr(self_test, "TRIAL_S", 1.0)
    monkeypatch.setattr(self_test, "files", lambda language, outside: {"main.py": "import time\ntime.sleep(600)\n"})
    began = time.monotonic()
    assert _kinds(self_test.judge(rig.broker, ("python",))) == {"python": "slow"}
    assert time.monotonic() - began < 10.0 and rig.folder() == []


@pytest.mark.stack
@needs_java
@pytest.mark.parametrize("broken, runs", [("python.exe", "java"), ("java.exe", "python")])
def test_one_language_that_does_not_start_leaves_the_other_one_on(rig, monkeypatch, broken, runs):
    spawn = win_spawn.spawn

    def refuse(argv, **options):
        if os.path.basename(argv[0]) == broken:
            raise OSError(2, "CreateProcessW failed")
        return spawn(argv, **options)
    monkeypatch.setattr(win_spawn, "spawn", refuse)
    off = "python" if runs == "java" else "java"
    failures = rig.broker.make_ready()
    assert _kinds(failures) == {off: "broken"}
    sentence = self_test.outage(failures)
    assert sentence == texts_de.BROKEN_DE.format(broken=f"{off.capitalize()}-Programme", works=f"{runs.capitalize()} und Blöcke")
    program = rig.run({"python": "print(1)\n", "java": "public class Main { }\n"}[off], off)
    assert program.said == [sentence] and program.end == {"ev": "exited", "code": 1, "kind": "refused"}, program.story()
    text = {"python": "print('ja')\n", "java": "public class Main { public static void main(String[] a) {"
            " System.out.println(\"ja\"); } }\n"}[runs]
    assert rig.run(text, runs).said == ["ja"]


@pytest.fixture
def planted(rig):
    """A file of the runtime the container may not read; the stand-in's container is this account."""
    path = rig.runtime / "runner" / "zu.txt"
    path.touch()
    path.chmod(0)
    yield path
    path.chmod(0o600)
    path.unlink()


@pytest.mark.depsfree
@pytest.mark.skipif(WINDOWS or os.geteuid() == 0, reason="Windows' own: test_a_file_that_was_moved_into_the_runtime_or_…")
def test_a_file_the_container_cannot_read_is_found_at_the_start_and_let_in(rig, monkeypatch, planted, caplog):
    monkeypatch.setattr(self_test, "LANGUAGES", ("python",))
    monkeypatch.setattr(product.win_acl, "grant_runtime", lambda sid, folder: planted.chmod(0o600))
    assert rig.broker.make_ready() == {} and str(planted) in caplog.text
    caplog.clear()
    assert rig.broker.make_ready() == {} and str(planted) not in caplog.text, "and then no more"


@pytest.mark.depsfree
@pytest.mark.skipif(WINDOWS or os.geteuid() == 0, reason="Windows' own: test_the_installers_entry_…")
def test_a_file_nobody_here_can_share_is_named_beside_what_does_not_run(rig, monkeypatch, planted):
    """Under Program Files only an administrator can: IT reads the name in the broker's log and in the station's event."""
    def refuse(sid, folder):
        raise PermissionError(5, f"the container cannot read {planted}")
    monkeypatch.setattr(product.win_acl, "grant_runtime", refuse)
    monkeypatch.setattr(self_test, "judge", lambda broker, languages: {"java": F("broken", "ended")})
    [(language, failure)] = rig.broker.make_ready().items()
    assert (language, failure.kind) == ("java", "broken") and str(planted) in failure.detail


# ── the wall ───────────────────────────────────────────────────────────────

@pytest.mark.stack
@needs_java
@pytest.mark.skipif(WINDOWS, reason="there the wall stands: test_a_hole_in_the_real_wall_is_seen")
@pytest.mark.parametrize("language", ["python", "java"])
@pytest.mark.parametrize("open_to_all", ["port", "path", "far"])
def test_a_wall_with_a_hole_serves_nobody(rig, monkeypatch, open_to_all, language):
    """The stand-in has no wall at all: only what ``fake_sandbox.Outside`` hides is out of reach. Each hole alone is seen by
    each language alone, and the wall is one: the other language, which met none, is not served either."""
    tried = []

    class Hole(fake_sandbox.Outside):
        def __init__(self, folder) -> None:
            super().__init__(folder)
            tried.append(1)
            self._real = REAL_OUTSIDE(folder)
            if self_test.LANGUAGES[len(tried) - 1] == language:
                setattr(self, open_to_all, ("127.0.0.1", self._real.port) if open_to_all == "far"
                        else getattr(self._real, open_to_all))

        def __exit__(self, *exc) -> None:
            super().__exit__(*exc)
            self._real.__exit__(*exc)
    monkeypatch.setattr(self_test, "Outside", Hole)
    failures = rig.broker.make_ready()
    assert _kinds(failures) == {"python": "wall", "java": "wall"} and "offen" in failures[language].detail, failures
    assert self_test.outage(failures) == texts_de.NOT_SAFE_DE
    for one, text in {"python": "print(1)\n", "java": "public class Main { }\n"}.items():
        assert rig.run(text, one).said == [texts_de.NOT_SAFE_DE]


@pytest.mark.depsfree
@pytest.mark.parametrize("answer, kind", [(TimeoutError("timed out"), "wall"), (None, "wall"),
                                          (PermissionError(13, "10013"), None), (OSError(101, "Network is unreachable"), None)])
def test_what_an_answer_from_far_away_means(rig, monkeypatch, answer, kind):
    """Nobody has that address, so nobody answers: a time-out says that Windows let the packet go. Windows' refusal is at
    once, and a PC without a network says nothing about the wall."""
    class Far(fake_sandbox.Outside):
        def __init__(self, folder) -> None:
            super().__init__(folder)
            self.far = REAL_OUTSIDE.far
    monkeypatch.setattr(self_test, "Outside", Far)
    plant = f"raise {type(answer).__name__}{answer.args!r}" if answer else "return None"
    files = self_test.files
    monkeypatch.setattr(self_test, "files", lambda language, outside: {"main.py": (
        f"import socket\ndef connect(address, timeout):\n    if address != {REAL_OUTSIDE.far!r}:\n        raise OSError\n    {plant}\n"
        "socket.create_connection = connect\n" + files(language, outside)["main.py"])})
    failures = self_test.judge(rig.broker, ("python",))
    assert _kinds(failures) == ({"python": kind} if kind else {}), failures


@pytest.mark.windows
def test_a_hole_in_the_real_wall_is_seen(rig, monkeypatch, record_property):
    """Once with the one file opened to the container: without this no Windows run has ever seen the self-test turn red."""
    class Hole(REAL_OUTSIDE):
        def __init__(self, folder) -> None:
            super().__init__(folder)
            subprocess.run(["icacls", self.path, "/grant", f"*{rig.container.sid}:(R)"], check=True, capture_output=True, timeout=60)
    monkeypatch.setattr(self_test, "Outside", Hole)
    failures = rig.broker.make_ready()
    record_property("with_a_hole", str(failures))
    assert _kinds(failures) == {"python": "wall", "java": "wall"} and "offen: Datei" in failures["python"].detail


@pytest.mark.windows
def test_the_far_address_lets_the_account_itself_wait(record_property):
    """The control of the way outwards: whoever is let out hears nothing at all, for as long as he waits."""
    import socket
    began = time.monotonic()
    try:
        socket.create_connection(REAL_OUTSIDE.far, timeout=2.0).close()
        said = "somebody answers"
    except OSError as error:
        said = repr(error)
    record_property("far_away_for_the_account", f"{said} after {time.monotonic() - began:.2f} s")
    assert said.startswith("TimeoutError"), "this network answers for an address nobody has: here the self-test proves less"


@pytest.mark.depsfree
@pytest.mark.skipif(WINDOWS, reason="there the wall stands")
def test_a_program_that_got_through_and_does_not_say_so_is_noticed_at_the_port(rig, monkeypatch):
    monkeypatch.setattr(self_test, "Outside", REAL_OUTSIDE)
    monkeypatch.setattr(self_test, "files", lambda language, outside: {"main.py": (
        "import robot, socket\nrobot.log('bereit')\n"
        f"socket.create_connection(('127.0.0.1', {outside.port}), timeout=5.0)\nprint('Größe')\n")})
    assert _kinds(self_test.judge(rig.broker, ("python",))) == {"python": "wall"}


@pytest.mark.depsfree
@pytest.mark.parametrize("kind, both", [("wall", True), ("held", True), ("broken", False), ("slow", False)])
def test_the_wall_and_the_folder_are_one_a_language_is_its_own(rig, monkeypatch, kind, both):
    found = {"python": F(kind, "no"), "java": None}
    monkeypatch.setattr(self_test, "_judge", lambda broker, language: found[language])
    assert _kinds(self_test.judge(rig.broker, ("python", "java"))) == {"python": kind, **({"java": kind} if both else {})}


@pytest.mark.depsfree
def test_nothing_is_tried_any_more_once_the_station_ended(rig, monkeypatch):
    monkeypatch.setattr(self_test, "_judge", lambda broker, language: pytest.fail("a program was started"))
    rig.broker._stopping.set()
    assert self_test.judge(rig.broker, ("python", "java")) == {}


@pytest.mark.depsfree
def test_what_a_program_must_not_reach_can_be_reached_by_the_broker(tmp_path):
    """The control: a port nobody answers on and a file that is not there would be „out of reach" for everybody."""
    with self_test.Outside(str(tmp_path)) as outside:
        assert outside.touched() is False
        [path] = os.listdir(tmp_path)
        assert os.path.join(str(tmp_path), path) == outside.path
        import socket
        socket.create_connection(("127.0.0.1", outside.port), timeout=5.0).close()
        assert outside.touched() is True, "a program that got through is seen from outside as well, whatever it says"
    assert os.listdir(tmp_path) == []


@pytest.mark.depsfree
def test_a_file_a_scanner_holds_ends_no_broker_and_goes_the_next_time(tmp_path, monkeypatch):
    unlink = os.unlink

    def held(path):
        raise PermissionError(13, "The process cannot access the file", path)
    monkeypatch.setattr(self_test.os, "unlink", held)
    with self_test.Outside(str(tmp_path)):
        pass
    assert len(os.listdir(tmp_path)) == 1
    monkeypatch.setattr(self_test.os, "unlink", unlink)
    (tmp_path / "edubotics-des-benutzers.txt").touch()
    with self_test.Outside(str(tmp_path)):
        pass
    assert os.listdir(tmp_path) == ["edubotics-des-benutzers.txt"], "and nothing that is not its own"


@pytest.mark.depsfree
def test_a_control_that_fails_proves_no_wall(rig, monkeypatch):
    def fails(*_args, **_options):
        raise OSError(10061, "refused")
    monkeypatch.setattr(self_test, "Outside", REAL_OUTSIDE)
    monkeypatch.setattr(self_test.socket, "create_connection", fails)
    failures = self_test.judge(rig.broker, ("python",))
    assert _kinds(failures) == {"python": "wall"} and "10061" in failures["python"].detail


# ── what is read ───────────────────────────────────────────────────────────

@pytest.mark.depsfree
@pytest.mark.parametrize("failures, sentence", [
    ({"java": F("broken", "")}, "Java-Programme starten auf diesem PC nicht. Python und Blöcke funktionieren weiter. "
                                "Bitte die IT informieren: Oft hilft es, EduBotics neu zu installieren."),
    ({"python": F("broken", ""), "java": F("broken", "")},
     "Python- und Java-Programme starten auf diesem PC nicht. Blöcke funktionieren weiter. "
     "Bitte die IT informieren: Oft hilft es, EduBotics neu zu installieren."),
    ({"python": F("slow", "")}, "Python-Programme brauchen auf diesem PC gerade zu lange zum Starten und bleiben deshalb aus. "
                                "Java und Blöcke funktionieren weiter. Bitte die Umgebung noch einmal starten."),
    ({"python": F("slow", ""), "java": F("broken", "")},
     "Python- und Java-Programme starten auf diesem PC nicht. Blöcke funktionieren weiter. "
     "Bitte die IT informieren: Oft hilft es, EduBotics neu zu installieren."),
    ({"python": F("wall", ""), "java": F("broken", "")},
     "Auf diesem PC können Python- und Java-Programme nicht sicher ausgeführt werden. Blöcke funktionieren weiter. "
     "Bitte die IT informieren."),
    ({"python": F("held", texts_de.NOT_CLEAN_DE)}, texts_de.NOT_CLEAN_DE),
    ({}, ""),
])
def test_the_sentence_names_what_is_really_wrong(failures, sentence):
    assert self_test.outage(failures) == sentence


# ── ``main``, from the station's start to its end, everywhere ──────────────

class StartedBroker:
    """``broker.main`` on the stand-in: the station's end of the channel, and how it ended."""

    def __init__(self, rig, monkeypatch) -> None:
        self.station, end = channel.pair()
        number = os.dup(end.number)
        end.close()
        monkeypatch.setattr(product, "sys", types.SimpleNamespace(platform="win32", stderr=sys.stderr))
        monkeypatch.setitem(sys.modules, "msvcrt", types.SimpleNamespace(
            SetErrorMode=lambda mode: 0, SEM_FAILCRITICALERRORS=1, SEM_NOGPFAULTERRORBOX=2, SEM_NOOPENFILEERRORBOX=0x8000,
            open_osfhandle=lambda handle, flags: handle))
        monkeypatch.setattr(win_spawn, "step_back", lambda: None)
        self.address = rig.address + "-main"
        monkeypatch.setenv(product.code_transport.CONTROL_PIPE_ENV, self.address)
        self._argv, self.code = ["--control", str(number), "--runtime", str(rig.runtime)], []
        self.thread = threading.Thread(target=lambda: self.code.append(product.main(self._argv)), daemon=True)

    def start(self) -> "StartedBroker":
        self.thread.start()
        return self

    def other(self, rig):
        """What ``sandbox_rig.Program`` asks of a rig, for this broker."""
        return types.SimpleNamespace(container=rig.container,
                                     connect=lambda: product.code_transport.connect(self.address, 10.0))

    def ends(self) -> int:
        self.thread.join(sandbox_rig.RUN_S)
        assert self.code, "main does not come back"
        return self.code[0]


@pytest.fixture
def main(rig, monkeypatch):
    if WINDOWS:
        pytest.skip("test_sandbox_station.py starts the real process")
    monkeypatch.setattr(self_test, "LANGUAGES", ("python",))
    made = StartedBroker(rig, monkeypatch)
    yield made
    made.station.close()


@pytest.mark.depsfree
@pytest.mark.parametrize("ending", ["shutdown", "gone"])
def test_a_station_that_ends_ends_the_program_and_the_broker(main, rig, ending):
    main.start()
    assert main.station.receive(60.0) == {"event": "ready", "message": ""}
    program = sandbox_rig.Program(main.other(rig), {"main.py": "import time\nprint('da')\ntime.sleep(600)\n"})
    program.line("da")
    pid = fake_sandbox.Job.made[-1].programs[-1].pid
    main.station.send("shutdown") if ending == "shutdown" else main.station.close()
    assert main.ends() == 0
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)
    program.close()


@pytest.mark.depsfree
@pytest.mark.parametrize("kind", ["broken", "wall", "slow"])
def test_nobody_is_served_when_nothing_runs(main, rig, monkeypatch, kind):
    """The package's first rule. The broker stays all the same: without it a student reads „läuft nicht, bitte die Umgebung
    neu starten", which helps against none of these."""
    monkeypatch.setattr(self_test, "LANGUAGES", ("python", "java"))
    failure = F(kind, "no")
    monkeypatch.setattr(self_test, "judge", lambda broker, languages: dict.fromkeys(languages, failure))
    main.start()
    event = main.station.receive(60.0)
    assert (event["event"], event["reason"]) == ("unavailable", kind) and "python: no" in event["detail"], event
    assert event["message"] == self_test.outage(dict.fromkeys(("python", "java"), failure))
    jobs = len(fake_sandbox.Job.made)
    program = sandbox_rig.Program(main.other(rig), {"main.py": "print(1)\n"}).wait()
    assert [event["ev"] for _, event in program.events] == ["started", "stdout", "exited"], program.story()
    assert program.said == [event["message"]] and program.end == {"ev": "exited", "code": 1, "kind": "refused"}
    assert len(fake_sandbox.Job.made) == jobs, "and nothing was started"
    main.station.send("shutdown")
    assert main.ends() == 0


@pytest.mark.depsfree
def test_a_folder_somebody_holds_is_asked_for_again(main, rig, monkeypatch):
    """„In einer Minute noch einmal versuchen": then it has to work without a new start of the environment."""
    monkeypatch.setattr(product, "HELD_AGAIN_S", 0.2)
    verdicts = [{"python": F("held", texts_de.NOT_CLEAN_DE)}, {"python": F("held", texts_de.NOT_CLEAN_DE)}, {}]
    waits: list = []
    monkeypatch.setattr(self_test, "judge", lambda broker, languages: waits.append(broker.judging) or verdicts.pop(0))
    main.start()
    told = [main.station.receive(60.0) for _ in range(2)]
    assert [(event["event"], event["message"]) for event in told] == [("unavailable", texts_de.NOT_CLEAN_DE), ("ready", "")]
    assert verdicts == [], "asked again until it went, and told when there was something new"
    assert waits == [True] * 3, "a program that comes meanwhile would take the trial's place"
    assert sandbox_rig.Program(main.other(rig), {"main.py": "print('geht')\n"}).wait().said == ["geht"]
    main.station.send("shutdown")
    assert main.ends() == 0


@pytest.mark.depsfree
def test_a_stopp_that_comes_during_the_self_test_ends_no_trial(main, rig, monkeypatch):
    """It was meant for a program of before; ended, the trial would say that the language is broken."""
    judge = self_test.judge

    def with_a_kill(broker, languages):
        hold = broker.hold

        def held(trial):
            hold(trial)
            conn = product.code_transport.connect(main.address, 10.0)
            product.supervisor.write_frame(conn, {"ev": "kill", "run_id": "von gestern"}, sandbox_rig.BYTES)
            assert product.supervisor.read_frame(conn, sandbox_rig.BYTES, timeout_s=10.0)["ev"] == "killed"
            conn.close()
        monkeypatch.setattr(broker, "hold", held)
        return judge(broker, languages)
    monkeypatch.setattr(self_test, "judge", with_a_kill)
    main.start()
    assert main.station.receive(60.0) == {"event": "ready", "message": ""}
    main.station.send("shutdown")
    assert main.ends() == 0


@pytest.mark.depsfree
def test_the_worst_of_two_reasons_is_the_one_told(main, monkeypatch):
    """A wall with a hole before anything else, whatever the other language died of."""
    monkeypatch.setattr(self_test, "LANGUAGES", ("python", "java"))
    monkeypatch.setattr(self_test, "judge", lambda broker, languages: {"python": F("broken", "no"), "java": F("wall", "no")})
    main.start()
    event = main.station.receive(60.0)
    assert (event["reason"], event["message"]) == ("wall", texts_de.NOT_SAFE_DE)
    main.station.send("shutdown")
    assert main.ends() == 0


@pytest.mark.depsfree
def test_ready_says_which_language_does_not_run(main, monkeypatch):
    monkeypatch.setattr(self_test, "LANGUAGES", ("python", "java"))
    failures = {"java": F("broken", "no")}
    monkeypatch.setattr(self_test, "judge", lambda broker, languages: dict(failures))
    main.start()
    assert main.station.receive(60.0) == {"event": "ready", "message": self_test.outage(failures)}
    main.station.send("shutdown")
    assert main.ends() == 0


@pytest.mark.depsfree
def test_a_start_while_the_self_test_runs_is_told_to_wait(main, rig, monkeypatch):
    """„Belegt, bitte kurz warten" is true; „läuft nicht, bitte neu starten" is not, and starts the self-test over."""
    begun, goes_on = threading.Event(), threading.Event()
    judge = self_test.judge

    def slowly(*how):
        begun.set()
        goes_on.wait(60.0)
        return judge(*how)
    monkeypatch.setattr(self_test, "judge", slowly)
    main.start()
    assert begun.wait(60.0)
    early = sandbox_rig.Program(main.other(rig), {"main.py": "print(1)\n"}).wait()
    assert early.end == {"ev": "busy"}, early.story()
    goes_on.set()
    assert main.station.receive(60.0)["event"] == "ready"
    main.station.send("shutdown")
    assert main.ends() == 0


@pytest.mark.depsfree
@pytest.mark.parametrize("what", ["the name is taken", "no name was given"])
def test_a_broker_without_its_pipe_says_so(main, rig, monkeypatch, what):
    if what == "no name was given":
        monkeypatch.delenv(product.code_transport.CONTROL_PIPE_ENV)
    else:
        monkeypatch.setenv(product.code_transport.CONTROL_PIPE_ENV, rig.address)
    main.start()
    event = main.station.receive(60.0)
    assert (event["event"], event["reason"], event["message"]) == ("unavailable", "control_pipe", texts_de.NO_PIPE_DE)
    assert main.ends() == edubotics_sandbox.EXIT_UNAVAILABLE
