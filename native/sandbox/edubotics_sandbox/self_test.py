# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Do Python and Java run on this PC, and does the wall stand? The installer's check asks it (``edubotics_host/selftest.py``), and
„EduBotics prüfen" in the start menu. No broker does it before a program.

    python -X utf8 -I -m edubotics_sandbox.self_test --runtime <the sandbox's folder>

It prints one line, ``{message, detail}``: ``message`` is empty, or the German sentence for whoever looks after the PC.

One Python and one Java program of ours go through all a student's goes through, and each is judged for itself: it has to
call the robot over its pipe, write its umlaut and end well. **And it has to run into the wall**: a port we listen on, a file
we wrote among the user's own, and the way out to the network are tried from inside. What closes the network is Windows'
filters, one for this PC's own ports and another for the rest, and an administrator can switch off more than he meant to. The
wall is one: a hole one language met is said of both.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import secrets
import socket
import sys
import tempfile
import threading
from typing import NamedTuple, Optional

from edubotics_sandbox import run_folder, texts_de
from edubotics_sandbox.broker import Broker
from edubotics_sandbox.run import Run, Runtime
from edubotics_sandbox.todays import L, code_transport, supervisor

LANGUAGES = ("python", "java")
TRIAL_S = 120.0                              # for one of the two programs, on a PC that has just unpacked them
SAYS = "Größe"
OPEN = "offen"                               # the first word of a program that reached what it must not
FAR = ("192.0.2.1", 80)                      # an address nobody has (RFC 5737, for documents): whoever is let out waits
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


class Failure(NamedTuple):
    """Why programs of a language do not run here."""

    kind: str                                # "wall" or "broken"
    detail: str                              # for the IT, in English


class Outside:
    """What no program in the container may reach: a port and a file of this PC, and an address beyond it. Nobody answers there,
    so a program that waits for an answer was let out: Windows' refusal comes at once (10013), and a PC without a network says
    that instead, which is no verdict. A word to this PC's own port is dropped, so there the silence is the wall."""

    far = FAR

    def __init__(self, folder: str) -> None:
        self._listener = socket.create_server(("127.0.0.1", 0))
        self.port = self._listener.getsockname()[1]
        file, self.path = tempfile.mkstemp(prefix="edubotics-wand-", suffix=".txt", dir=folder)
        os.write(file, b"EduBotics")
        os.close(file)                       # one that we hold open would be refused to a program by that alone

    def __enter__(self) -> "Outside":
        return self

    def __exit__(self, *_exc) -> None:
        self._listener.close()
        with contextlib.suppress(OSError):   # a scanner holds it
            os.unlink(self.path)

    def control(self) -> None:
        """We reach both, or a refusal from inside would say nothing. ``OSError`` when we do not."""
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


def files(language: str, outside: Outside) -> dict:
    """The trial program. A path reads the same as a text of either language."""
    name, text = {"python": ("main.py", _PYTHON), "java": ("Main.java", _JAVA)}[language]
    for word, value in (("FAR_HOST", outside.far[0]), ("FAR_PORT", outside.far[1]), ("PORT", outside.port), ("PATH", outside.path)):
        text = text.replace(word, json.dumps(value, ensure_ascii=False))
    return {name: text}


def judge(broker: Broker) -> dict:
    """The languages that do not run here, each with its ``Failure``."""
    try:
        broker.make_room()
    except OSError as error:
        return dict.fromkeys(LANGUAGES, Failure("wall", f"this PC gives no container ({error})"))
    failures = {language: failure for language in LANGUAGES if (failure := _judge(broker, language)) is not None}
    hole = next((failure for failure in failures.values() if failure.kind == "wall"), None)
    return failures if hole is None else {**dict.fromkeys(LANGUAGES, hole), **failures}


def _judge(broker: Broker, language: str) -> Optional[Failure]:
    try:
        with Outside(broker.container.local) as outside:
            outside.control()
            return _Trial(language, files(language, outside), broker).failure(outside)
    except OSError as error:
        return Failure("wall", f"nothing to try the wall with ({type(error).__name__}: {error})")


def outage(failures: dict) -> str:
    """What does not run on this PC and what to do about it, or nothing."""
    if not failures:
        return ""
    if any(failure.kind == "wall" for failure in failures.values()):
        return texts_de.NOT_SAFE_DE
    names = {"python": "Python", "java": "Java"}
    return texts_de.BROKEN_DE.format(
        broken="- und ".join(names[language] for language in names if language in failures) + "-Programme",
        works=" und ".join([*(names[language] for language in names if language not in failures), "Blöcke"]))


class _Trial(Run):
    """A program of ours through all a student's goes through; the robot at the other end of its pipe says yes to everything
    and writes down what it was asked."""

    def __init__(self, language: str, project: dict, broker: Broker) -> None:
        self._robot, name = code_transport.listen_for_run(broker.container.sid, 2)
        self._robot.settimeout(supervisor.RECV_TIMEOUT_S)
        self.calls: list = []
        self.heard: list = []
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

    def failure(self, outside: Outside) -> Optional[Failure]:
        answers = threading.Thread(target=self._answer, daemon=True, name="self-test-robot")
        answers.start()
        ending = threading.Timer(TRIAL_S, self.kill)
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
        detail = (f"ended {ended}{f' after {TRIAL_S:.0f} s, by us' if self._killed.is_set() else ''}, wrote {said}, called {self.calls}, "
                  f"errors {errors[-3:]}{self._not_started}")
        if outside.touched() or any(line.startswith(OPEN) for line in said):
            return Failure("wall", detail)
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


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="edubotics_sandbox.self_test")
    parser.add_argument("--runtime", required=True)
    broker = Broker(Runtime(os.path.abspath(parser.parse_args(argv).runtime)), "")
    failures = judge(broker)
    if broker.container is not None:
        run_folder.throw_away(broker.container.folder)
    print(json.dumps({"message": outage(failures), "detail": "; ".join(f"{one}: {why.detail}" for one, why in failures.items())}), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
