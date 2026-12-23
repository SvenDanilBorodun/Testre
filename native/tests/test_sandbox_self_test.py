# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What the broker finds out before it serves anybody (spec C, C6-03, „The fallback is a runtime rule"): that the wall stands,
and which of the two languages runs, each judged for itself; and what the teacher and the student read about it."""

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
def test_both_languages_run_and_leave_nothing(rig):
    assert self_test.judge(rig.broker, ("python", "java")) == {}
    assert rig.broker._run.run_id == "self-test-java" and rig.folder() == []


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
    monkeypatch.setattr(product.win_acl, "grant_runtime", lambda sid, folder: None)
    off = "python" if runs == "java" else "java"
    failures = rig.broker.make_ready()
    assert _kinds(failures) == {off: "broken"}
    sentence = self_test.outage(failures)
    assert sentence == texts_de.BROKEN_DE.format(broken=f"{off.capitalize()}-Programme", works=f"{runs.capitalize()} und Blöcke")
    program = rig.run({"python": "print(1)\n", "java": "public class Main { }\n"}[off], off)
    assert program.said == [sentence] and program.end == {"ev": "exited", "code": 1}, program.story()
    text = {"python": "print('ja')\n", "java": "public class Main { public static void main(String[] a) {"
            " System.out.println(\"ja\"); } }\n"}[runs]
    assert rig.run(text, runs).said == ["ja"]


@pytest.mark.depsfree
def test_the_container_is_let_into_its_folder_once_and_only_the_broken_try_again(rig, monkeypatch):
    asked, granted = [], []
    answers = [{"java": F("broken", "no")}, {}]
    monkeypatch.setattr(product.self_test, "judge", lambda broker, languages: asked.append(languages) or answers.pop(0))
    monkeypatch.setattr(product.win_acl, "grant_runtime", lambda sid, folder: granted.append((sid, folder)))
    assert rig.broker.make_ready() == {}
    assert asked == [("python", "java"), ("java",)] and granted == [(rig.container.sid, str(rig.runtime))]


@pytest.mark.depsfree
@pytest.mark.parametrize("kind, tried", [("broken", 1), ("wall", 0), ("slow", 0)])
def test_no_second_try_where_none_can_help(rig, monkeypatch, kind, tried):
    """A folder that is not ours to share, a wall with a hole, a PC that is too slow."""
    asked, grants = [], []
    monkeypatch.setattr(product.self_test, "judge",
                        lambda broker, languages: asked.append(1) or {"python": F(kind, "no")})

    def refuse(*_):
        grants.append(1)
        raise PermissionError(5, "SetNamedSecurityInfoW failed")
    monkeypatch.setattr(product.win_acl, "grant_runtime", refuse)
    failures = rig.broker.make_ready()
    assert _kinds(failures) == {"python": kind} and len(asked) == 1 and len(grants) == tried
    assert ("SetNamedSecurityInfoW failed" in failures["python"].detail) is bool(tried)


# ── the wall ───────────────────────────────────────────────────────────────

@pytest.mark.stack
@needs_java
@pytest.mark.skipif(WINDOWS, reason="there the wall stands; run 2 takes the firewall's profiles off instead")
@pytest.mark.parametrize("open_to_all", ["port", "path"])
def test_a_wall_with_a_hole_serves_nobody(rig, monkeypatch, open_to_all):
    """The stand-in has no wall at all: only what ``fake_sandbox.Outside`` hides is out of reach. Each hole alone, in each
    language, is enough."""
    class Hole(fake_sandbox.Outside):
        def __init__(self, folder) -> None:
            super().__init__(folder)
            self._real = REAL_OUTSIDE(folder)
            setattr(self, open_to_all, getattr(self._real, open_to_all))

        def __exit__(self, *exc) -> None:
            super().__exit__(*exc)
            self._real.__exit__(*exc)
    monkeypatch.setattr(self_test, "Outside", Hole)
    failures = rig.broker.make_ready()
    assert _kinds(failures) == {"python": "wall", "java": "wall"}, failures
    assert self_test.outage(failures) == texts_de.NOT_SAFE_DE


@pytest.mark.depsfree
@pytest.mark.skipif(WINDOWS, reason="there the wall stands")
def test_a_program_that_got_through_and_does_not_say_so_is_noticed_at_the_port(rig, monkeypatch):
    monkeypatch.setattr(self_test, "Outside", REAL_OUTSIDE)
    monkeypatch.setattr(self_test, "files", lambda language, outside: {"main.py": (
        "import robot, socket\nrobot.log('bereit')\n"
        f"socket.create_connection(('127.0.0.1', {outside.port}), timeout=5.0)\nprint('Größe')\n")})
    assert _kinds(self_test.judge(rig.broker, ("python",))) == {"python": "wall"}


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
                                "Bitte die IT bitten, EduBotics neu zu installieren."),
    ({"python": F("broken", ""), "java": F("broken", "")},
     "Python- und Java-Programme starten auf diesem PC nicht. Blöcke funktionieren weiter. "
     "Bitte die IT bitten, EduBotics neu zu installieren."),
    ({"python": F("slow", "")}, "Python-Programme brauchen auf diesem PC gerade zu lange zum Starten und bleiben deshalb aus. "
                                "Java und Blöcke funktionieren weiter. Bitte die Umgebung noch einmal starten."),
    ({"python": F("slow", ""), "java": F("broken", "")},
     "Python- und Java-Programme starten auf diesem PC nicht. Blöcke funktionieren weiter. "
     "Bitte die IT bitten, EduBotics neu zu installieren."),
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
    other = types.SimpleNamespace(container=rig.container, connect=lambda: product.code_transport.connect(main.address, 10.0))
    program = sandbox_rig.Program(other, {"main.py": "import time\nprint('da')\ntime.sleep(600)\n"})
    program.line("da")
    pid = fake_sandbox.Job.made[-1].programs[-1].pid
    main.station.send("shutdown") if ending == "shutdown" else main.station.close()
    assert main.ends() == 0
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)
    program.close()


@pytest.mark.depsfree
@pytest.mark.parametrize("kind", ["broken", "wall", "slow"])
def test_nobody_is_served_when_nothing_runs(main, monkeypatch, kind):
    """The package's first rule."""
    monkeypatch.setattr(self_test, "LANGUAGES", ("python", "java"))
    failure = F(kind, "no")
    monkeypatch.setattr(self_test, "judge", lambda broker, languages: dict.fromkeys(languages, failure))
    monkeypatch.setattr(product.win_acl, "grant_runtime", lambda sid, folder: None)
    main.start()
    event = main.station.receive(60.0)
    assert (event["event"], event["reason"]) == ("unavailable", kind) and "python: no" in event["detail"], event
    assert event["message"] == self_test.outage(dict.fromkeys(("python", "java"), failure))
    assert main.ends() == edubotics_sandbox.EXIT_UNAVAILABLE
    with pytest.raises(OSError):
        product.code_transport.connect(main.address, 0.5)


@pytest.mark.depsfree
def test_the_worst_of_two_reasons_is_the_one_told(main, monkeypatch):
    """A wall with a hole before anything else, whatever the other language died of."""
    monkeypatch.setattr(self_test, "LANGUAGES", ("python", "java"))
    monkeypatch.setattr(self_test, "judge", lambda broker, languages: {"python": F("broken", "no"), "java": F("wall", "no")})
    monkeypatch.setattr(product.win_acl, "grant_runtime", lambda sid, folder: None)
    main.start()
    event = main.station.receive(60.0)
    assert (event["reason"], event["message"]) == ("wall", texts_de.NOT_SAFE_DE)
    assert main.ends() == edubotics_sandbox.EXIT_UNAVAILABLE


@pytest.mark.depsfree
def test_ready_says_which_language_does_not_run(main, monkeypatch):
    monkeypatch.setattr(self_test, "LANGUAGES", ("python", "java"))
    failures = {"java": F("broken", "no")}
    monkeypatch.setattr(self_test, "judge", lambda broker, languages: dict(failures))
    monkeypatch.setattr(product.win_acl, "grant_runtime", lambda sid, folder: None)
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
    other = types.SimpleNamespace(container=rig.container, connect=lambda: product.code_transport.connect(main.address, 10.0))
    early = sandbox_rig.Program(other, {"main.py": "print(1)\n"}).wait()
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
