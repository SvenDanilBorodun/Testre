# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What the installer's check asks of the sandbox (spec C, C6-03, C7-01): whether each of the two languages runs on this PC and
whether the wall stands, and what whoever installs reads about it. No broker asks it (``test_sandbox_room.py``)."""

from __future__ import annotations

import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import fake_sandbox  # noqa: E402
import own_computer  # noqa: E402
import sandbox_rig  # noqa: E402
from sandbox_rig import WINDOWS, product  # noqa: E402

from edubotics_sandbox import self_test, texts_de, win_spawn  # noqa: E402

needs_java = pytest.mark.skipif(not WINDOWS and sandbox_rig.java_home() is None, reason="no JDK 21 on this machine")
REAL_OUTSIDE = self_test.Outside               # the rig puts the stand-in's in its place, where there is no wall
F = self_test.Failure


@pytest.fixture
def rig(monkeypatch, tmp_path):
    with sandbox_rig.rig(monkeypatch, tmp_path) as made:
        yield made


@pytest.fixture
def only_python(monkeypatch):
    monkeypatch.setattr(self_test, "LANGUAGES", ("python",))


def _kinds(failures: dict) -> dict:
    return {language: failure.kind for language, failure in failures.items()}


# ── the two languages ──────────────────────────────────────────────────────

@pytest.mark.stack
@needs_java
def test_both_languages_run_and_one_line_says_so(rig, monkeypatch, capsys):
    monkeypatch.setattr(self_test, "Broker", lambda *how: product.Broker(*how))
    assert self_test.main(["--runtime", str(rig.runtime)]) == 0
    assert json.loads(capsys.readouterr().out) == {"message": "", "detail": ""} and rig.folder() == []


@pytest.mark.stack
@needs_java
@pytest.mark.parametrize("broken, runs", [("python.exe", "java"), ("javac.exe", "python"), ("java.exe", "python")])
def test_a_language_that_does_not_start_is_named_with_windows_reason_and_the_other_one_is_not(rig, monkeypatch, capsys, broken, runs):
    spawn = win_spawn.spawn

    def refuse(argv, **options):
        if os.path.basename(argv[0]) == broken:
            raise OSError(2, "CreateProcessW failed")
        return spawn(argv, **options)
    monkeypatch.setattr(win_spawn, "spawn", refuse)
    self_test.main(["--runtime", str(rig.runtime)])
    said, off = json.loads(capsys.readouterr().out), "python" if runs == "java" else "java"
    assert said["message"] == texts_de.BROKEN_DE.format(broken=f"{off.capitalize()}-Programme", works=f"{runs.capitalize()} und Blöcke")
    assert said["detail"].startswith(f"{off}: ") and "CreateProcessW failed" in said["detail"], said


@pytest.mark.depsfree
@pytest.mark.parametrize("program", ["raise SystemExit(3)\n", "print('noch etwas')\n"])
def test_a_trial_asks_for_the_end_and_for_nothing_but_its_words(rig, monkeypatch, only_python, program):
    files = self_test.files
    monkeypatch.setattr(self_test, "files", lambda language, outside: {
        "main.py": files(language, outside)["main.py"] + program})
    failures = self_test.judge(rig.broker)
    assert _kinds(failures) == {"python": "broken"} and failures["python"].detail.startswith("ended ["), failures


@pytest.mark.depsfree
@pytest.mark.parametrize("program", ["import robot\nrobot.log('bereit')\nprint('Gr\\ufffd\\ufffde')\n", "print('Größe')\n"])
def test_a_trial_asks_for_the_umlaut_and_for_the_robot(rig, monkeypatch, only_python, program):
    monkeypatch.setattr(self_test, "files", lambda language, outside: {"main.py": program})
    assert _kinds(self_test.judge(rig.broker)) == {"python": "broken"}


@pytest.mark.depsfree
def test_a_trial_that_hangs_is_ended_and_the_it_reads_that_we_ended_it(rig, monkeypatch, only_python):
    monkeypatch.setattr(self_test, "TRIAL_S", 1.0)
    monkeypatch.setattr(self_test, "files", lambda language, outside: {"main.py": "import time\ntime.sleep(600)\n"})
    began = time.monotonic()
    failure = self_test.judge(rig.broker)["python"]
    assert failure.kind == "broken" and "after 1 s, by us" in failure.detail
    assert time.monotonic() - began < 10.0 and rig.folder() == []


# ── the wall ───────────────────────────────────────────────────────────────

@pytest.mark.depsfree
def test_a_pc_that_gives_no_container_has_no_wall(rig, monkeypatch):
    def refuse():
        raise OSError(5, "CreateAppContainerProfile failed")
    monkeypatch.setattr(win_spawn, "open_container", refuse)
    failures = self_test.judge(rig.broker)
    assert _kinds(failures) == {"python": "wall", "java": "wall"} and "CreateAppContainerProfile" in failures["python"].detail
    assert self_test.outage(failures) == texts_de.NOT_SAFE_DE and fake_sandbox.Job.made == []


@pytest.mark.stack
@needs_java
@pytest.mark.skipif(WINDOWS, reason="there the wall stands: test_a_hole_in_the_real_wall_is_seen")
@pytest.mark.parametrize("language", ["python", "java"])
@pytest.mark.parametrize("open_to_all", ["port", "path", "far"])
def test_a_wall_with_a_hole_is_said_of_both_languages(rig, monkeypatch, open_to_all, language):
    """The stand-in has no wall at all: only what ``fake_sandbox.Outside`` hides is out of reach. Each hole alone is seen by
    each language alone, and the wall is one."""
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
    failures = self_test.judge(rig.broker)
    assert _kinds(failures) == {"python": "wall", "java": "wall"} and "offen" in failures[language].detail, failures
    assert self_test.outage(failures) == texts_de.NOT_SAFE_DE


@pytest.mark.depsfree
@pytest.mark.parametrize("answer, kind", [(TimeoutError("timed out"), "wall"), (None, "wall"),
                                          (PermissionError(13, "10013"), None), (OSError(101, "Network is unreachable"), None)])
def test_what_an_answer_from_far_away_means(rig, monkeypatch, only_python, answer, kind):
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
    assert _kinds(self_test.judge(rig.broker)) == ({"python": kind} if kind else {})


@pytest.mark.stack
@needs_java
def test_java_too_says_that_nobody_answered(rig, monkeypatch):
    files, far = self_test.files, REAL_OUTSIDE.far

    class Far(fake_sandbox.Outside):
        def __init__(self, folder) -> None:
            super().__init__(folder)
            self.far = far

    def waits(language, outside):
        text, asks = files(language, outside)["Main.java"], f'new java.net.InetSocketAddress("{far[0]}", {far[1]}), 1000);'
        assert text.count(asks) == 1
        return {"Main.java": text.replace(asks, asks.replace("1000", "waits()")).replace(
            "public class Main {", "public class Main { static int waits() throws java.io.IOException {"
            " throw new java.net.SocketTimeoutException(); }")}
    monkeypatch.setattr(self_test, "LANGUAGES", ("java",))
    monkeypatch.setattr(self_test, "Outside", Far)
    monkeypatch.setattr(self_test, "files", waits)
    failures = self_test.judge(rig.broker)
    assert _kinds(failures) == {"java": "wall"} and "offen: Internet" in failures["java"].detail, failures


@pytest.mark.windows
def test_a_hole_in_the_real_wall_is_seen(rig, monkeypatch, record_property):
    """Once with the one file opened to the container: without this no Windows run has ever seen the self-test turn red."""
    class Hole(REAL_OUTSIDE):
        def __init__(self, folder) -> None:
            super().__init__(folder)
            subprocess.run(["icacls", self.path, "/grant", f"*{rig.container.sid}:(R)"], check=True, capture_output=True, timeout=60)
    monkeypatch.setattr(self_test, "Outside", Hole)
    failures = self_test.judge(rig.broker)
    record_property("with_a_hole", str(failures))
    assert _kinds(failures) == {"python": "wall", "java": "wall"} and "offen: Datei" in failures["python"].detail


@pytest.mark.windows
def test_the_far_address_lets_the_account_itself_wait(record_property):
    """The control of the way outwards: whoever is let out hears nothing at all, for as long as he waits."""
    began = time.monotonic()
    try:
        with own_computer.on_purpose():
            socket.create_connection(REAL_OUTSIDE.far, timeout=2.0).close()
        said = "somebody answers"
    except OSError as error:
        said = repr(error)
    record_property("far_away_for_the_account", f"{said} after {time.monotonic() - began:.2f} s")
    assert said.startswith("TimeoutError"), "this network answers for an address nobody has: here the self-test proves less"


@pytest.mark.depsfree
@pytest.mark.skipif(WINDOWS, reason="there the wall stands")
def test_a_program_that_got_through_and_does_not_say_so_is_noticed_at_the_port(rig, monkeypatch, only_python):
    monkeypatch.setattr(self_test, "Outside", REAL_OUTSIDE)
    monkeypatch.setattr(self_test, "files", lambda language, outside: {"main.py": (
        "import robot, socket\nrobot.log('bereit')\n"
        f"socket.create_connection(('127.0.0.1', {outside.port}), timeout=5.0)\nprint('Größe')\n")})
    assert _kinds(self_test.judge(rig.broker)) == {"python": "wall"}


@pytest.mark.depsfree
def test_what_a_program_must_not_reach_can_be_reached_by_us(tmp_path):
    """The control: a port nobody answers on and a file that is not there would be „out of reach" for everybody."""
    with self_test.Outside(str(tmp_path)) as outside:
        assert outside.touched() is False
        [path] = os.listdir(tmp_path)
        assert os.path.join(str(tmp_path), path) == outside.path
        outside.control()
        socket.create_connection(("127.0.0.1", outside.port), timeout=5.0).close()
        assert outside.touched() is True, "a program that got through is seen from outside as well, whatever it says"
    assert os.listdir(tmp_path) == []


@pytest.mark.depsfree
def test_a_control_that_fails_proves_no_wall(rig, monkeypatch, only_python):
    def fails(*_args, **_options):
        raise OSError(10061, "refused")
    monkeypatch.setattr(self_test, "Outside", REAL_OUTSIDE)
    monkeypatch.setattr(self_test.socket, "create_connection", fails)
    failures = self_test.judge(rig.broker)
    assert _kinds(failures) == {"python": "wall"} and "10061" in failures["python"].detail


# ── what is read ───────────────────────────────────────────────────────────

@pytest.mark.depsfree
@pytest.mark.parametrize("failures, sentence", [
    ({"java": F("broken", "")}, "Java-Programme starten auf diesem PC nicht. Python und Blöcke funktionieren weiter. "
                                "Bitte die IT informieren: Oft hilft es, EduBotics neu zu installieren."),
    ({"python": F("broken", ""), "java": F("broken", "")},
     "Python- und Java-Programme starten auf diesem PC nicht. Blöcke funktionieren weiter. "
     "Bitte die IT informieren: Oft hilft es, EduBotics neu zu installieren."),
    ({"python": F("wall", ""), "java": F("broken", "")},
     "Auf diesem PC können Python- und Java-Programme nicht sicher ausgeführt werden. Blöcke funktionieren weiter. "
     "Bitte die IT informieren."),
    ({}, ""),
])
def test_the_sentence_names_what_is_really_wrong(failures, sentence):
    assert self_test.outage(failures) == sentence
