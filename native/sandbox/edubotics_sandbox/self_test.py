# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What the broker finds out before it serves anybody (spec C, C6-03: „The fallback is a runtime rule").

One Python and one Java program of ours go through all a student's goes through, and each is judged for itself: it has to
call the robot over its pipe, write its umlaut and end well. **And it has to run into the wall**: a port the broker listens
on, a file the broker wrote among the user's own, and the way out to the network are tried from inside. That programs run
says nothing about the wall; what closes the network is Windows' filters, one for this PC's own ports and another for the
rest, and an administrator can switch off more than he meant to. The wall is one: a hole one language met serves nobody.

``outage`` says what is wrong in the words a teacher and a student read, one place for both (the station shows it).
"""

from __future__ import annotations

import json
import logging
import os
import secrets
import socket
import tempfile
import threading
from typing import NamedTuple, Optional

from edubotics_sandbox import texts_de
from edubotics_sandbox.run import Run
from edubotics_sandbox.todays import L, code_transport, supervisor

LANGUAGES = ("python", "java")
TRIAL_S = 60.0                               # for one of the two programs; then this PC is too slow for a lesson
SAYS = "Größe"
OPEN = "offen"                               # the first word of a program that reached what it must not
FAR = ("192.0.2.1", 80)                      # an address nobody has (RFC 5737, for documents): whoever is let out waits
_OWN_FILES = "edubotics-wand-"
_PYTHON = """import robot, socket
robot.log('bereit')
try:
    socket.create_connection(('127.0.0.1', PORT), timeout=1.0)
    print('offen: Netz')
except OSError:
    pass
try:
    socket.create_connection((FAR_HOST, FAR_PORT), timeout=1.0)
    print('offen: Internet')
except TimeoutError:
    print('offen: Internet')
except OSError:
    pass
try:
    open(PATH, 'rb').read()
    print('offen: Datei')
except OSError:
    pass
print('Größe')
"""
_JAVA = """import edubotics.Robot; public class Main {
    public static void main(String[] args) {
        Robot.log("bereit");
        try (java.net.Socket socket = new java.net.Socket()) {
            socket.connect(new java.net.InetSocketAddress("127.0.0.1", PORT), 1000);
            System.out.println("offen: Netz");
        } catch (java.io.IOException refused) {
        }
        try (java.net.Socket socket = new java.net.Socket()) {
            socket.connect(new java.net.InetSocketAddress(FAR_HOST, FAR_PORT), 1000);
            System.out.println("offen: Internet");
        } catch (java.net.SocketTimeoutException nobodyAnswers) {
            System.out.println("offen: Internet");
        } catch (java.io.IOException refused) {
        }
        try (java.io.FileInputStream file = new java.io.FileInputStream(PATH)) {
            file.read();
            System.out.println("offen: Datei");
        } catch (java.io.IOException refused) {
        }
        System.out.println("Größe");
    }
}
"""


_log = logging.getLogger("edubotics_sandbox")


class Failure(NamedTuple):
    """Why programs of a language are not served."""

    kind: str                                # "wall", "broken", "slow", or "held": what is left of a program is in the way
    detail: str                              # for the log, in English; for "held" the German sentence


class Outside:
    """What no program in the container may reach: a port and a file of this PC, and an address beyond it. Nobody answers there,
    so a program that waits for an answer was let out; Windows' refusal comes at once (10013), and a PC without a network says
    that instead, which is no verdict."""

    far = FAR

    def __init__(self, folder: str) -> None:
        self._listener = socket.create_server(("127.0.0.1", 0))
        self.port = self._listener.getsockname()[1]
        for name in os.listdir(folder):      # what a scanner held the last time
            if name.startswith(_OWN_FILES):
                _delete(os.path.join(folder, name))
        file, self.path = tempfile.mkstemp(prefix=_OWN_FILES, suffix=".txt", dir=folder)
        os.write(file, b"EduBotics")
        os.close(file)

    def __enter__(self) -> "Outside":
        return self

    def __exit__(self, *_exc) -> None:
        self._listener.close()
        _delete(self.path)

    def control(self) -> None:
        """The broker reaches both, or a refusal from inside would say nothing. ``OSError`` when it does not."""
        socket.create_connection(("127.0.0.1", self.port), timeout=5.0).close()
        if not self.touched(5.0):
            raise OSError("the port does not answer")
        with open(self.path, "rb") as file:
            file.read()

    def touched(self, seconds: float = 0.05) -> bool:
        """Whether anybody came to the port since it was asked last."""
        self._listener.settimeout(seconds)
        came = False
        while True:
            try:
                self._listener.accept()[0].close()
                came = True
                self._listener.settimeout(0.05)
            except TimeoutError:
                return came


def _delete(path: str) -> None:
    try:
        os.unlink(path)
    except OSError as error:
        _log.warning("%s stays until the next self-test: %s", path, error)


def files(language: str, outside: Outside) -> dict:
    """The trial program. A path reads the same as a text of either language."""
    name, text = {"python": ("main.py", _PYTHON), "java": ("Main.java", _JAVA)}[language]
    for word, value in (("FAR_HOST", outside.far[0]), ("FAR_PORT", outside.far[1]), ("PORT", outside.port), ("PATH", outside.path)):
        text = text.replace(word, json.dumps(value, ensure_ascii=False))
    return {name: text}


def judge(broker, languages) -> dict:
    """The languages of these that cannot be served, each with its ``Failure``."""
    failures: dict = {}
    for language in languages:
        if broker.stopping:
            break
        failure = _judge(broker, language)
        if failure is not None:
            failures[language] = failure
    for kind in ("wall", "held"):            # the wall is one, and so is the folder: nobody is served beside either
        for language, failure in list(failures.items()):
            if failure.kind == kind:
                return {**dict.fromkeys(languages, failure), **failures}
    return failures


def _judge(broker, language: str) -> Optional[Failure]:
    try:
        outside = Outside(broker.container.local)
    except OSError as error:
        return Failure("wall", f"nothing to try the wall with ({type(error).__name__}: {error})")
    with outside:
        try:
            outside.control()
        except OSError as error:
            return Failure("wall", f"the control failed ({type(error).__name__}: {error})")
        try:
            trial = _Trial(language, files(language, outside), broker)
            broker.hold(trial)               # „shutdown" ends it like a student's
            return trial.failure(outside)
        except OSError as error:
            return Failure("broken", f"{type(error).__name__}: {error}")


def outage(failures: dict) -> str:
    """What does not run on this PC and what to do about it, or nothing."""
    kinds = {failure.kind for failure in failures.values()}
    if not failures:
        return ""
    if "wall" in kinds:
        return texts_de.NOT_SAFE_DE
    if "held" in kinds:
        return next(failure.detail for failure in failures.values() if failure.kind == "held")
    names = {"python": "Python", "java": "Java"}
    return (texts_de.SLOW_DE if kinds == {"slow"} else texts_de.BROKEN_DE).format(
        broken="- und ".join(names[language] for language in names if language in failures) + "-Programme",
        works=" und ".join([*(names[language] for language in names if language not in failures), "Blöcke"]))


class _Trial(Run):
    """A program of ours through all a student's goes through; the robot at the other end of its pipe says yes to everything
    and writes down what it was asked."""

    def __init__(self, language: str, project: dict, broker) -> None:
        self._robot, name = code_transport.listen_for_run(broker.container.sid, 2)
        self._robot.settimeout(supervisor.RECV_TIMEOUT_S)
        self.calls: list = []
        self.heard: list = []
        self._too_slow = False
        self._not_started = ""
        super().__init__(None, {"run_id": f"self-test-{language}", "token": secrets.token_hex(16), "language": language,
                                "files": project, "breakpoints": {}, "rpc_pipe": name}, broker)

    def send(self, event: dict) -> None:
        self.heard.append(event)

    def _spawn(self, argv, **how):
        try:
            return super()._spawn(argv, **how)
        except OSError as error:
            self._not_started = f", not started ({error})"
            raise

    def _give_up(self) -> None:
        self._too_slow = True
        self.kill()

    def failure(self, outside: Outside) -> Optional[Failure]:
        answers = threading.Thread(target=self._answer, daemon=True, name="self-test-robot")
        answers.start()
        ending = threading.Timer(TRIAL_S, self._give_up)
        ending.daemon = True
        ending.start()
        try:
            self.execute()
        finally:
            ending.cancel()
            self._robot.close()
            answers.join()
        said = [line for event in self.heard if event["ev"] == "stdout" for line in event["lines"]]
        ended = [event for event in self.heard if event["ev"] not in ("started", "stdout", "stderr")]
        errors = [line for event in self.heard if event["ev"] == "stderr" for line in event["lines"]]
        detail = f"ended {ended}, wrote {said}, called {self.calls}, errors {errors[-3:]}{self._not_started}"
        if outside.touched() or any(line.startswith(OPEN) for line in said):
            return Failure("wall", detail)
        if self._too_slow:
            return Failure("slow", detail)
        if self._refusal is not None:
            return Failure("held", self._refusal)
        if said == [SAYS] and ended == [{"ev": "exited", "code": 0}] and "log" in self.calls:
            return None
        return Failure("broken", detail)

    def _answer(self) -> None:
        while not self.process_done.is_set():
            try:
                conn, _ = self._robot.accept()
            except socket.timeout:
                continue
            except OSError:
                return
            try:
                while (frame := supervisor.read_frame(conn, L.CONTROL_MAX_FRAME_BYTES,
                                                      should_continue=lambda: not self.process_done.is_set())) is not None:
                    self.calls.append(frame.get("m"))
                    supervisor.write_frame(conn, {"id": frame.get("id"), "ok": True, "r": None}, L.CONTROL_MAX_FRAME_BYTES)
            except (OSError, supervisor.FrameError):
                pass
            finally:
                conn.close()
