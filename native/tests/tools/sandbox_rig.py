# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A broker of the sandbox with a robot tier's two pipes at hand, for the tests (spec C, C6-03).

On Windows everything is real: the product's broker, container, job and pipes, the sandbox's folder staged by
``native/packaging/stage_sandbox.py`` from the interpreter that runs the tests and the JDK of ``jdk.pin``. Elsewhere the wall
is ``fake_sandbox``'s and the interpreter this one; the broker, the runner and the student's side are the product's in both
cases, so one test says one thing on every platform.

GitHub's Windows machine runs the tests in session 0, on the window station of a scheduled task, whose access list names no
container: ``ctypes`` and ``java`` need ``user32``, and that does not load there. A student's own session has such entries.
``granted_window_station`` gives the station what spike S1 found missing (``native/spikes/windows/sandbox/winsta.py``) and
takes it back; the product does nothing of the kind.
"""

from __future__ import annotations

import atexit
import contextlib
import functools
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time

REPO = Path(__file__).resolve().parents[3]
for _root in ("native/sandbox", "native/engine", "native/tests/tools"):
    if str(REPO / _root) not in sys.path:
        sys.path.insert(0, str(REPO / _root))
import fake_sandbox  # noqa: E402
import own_computer  # noqa: E402

from edubotics_proc import sandbox  # noqa: E402
from edubotics_sandbox import broker as product  # noqa: E402
from edubotics_sandbox import run, run_folder, win_acl, win_spawn  # noqa: E402

WINDOWS = sys.platform == "win32"
# A program's whole run took 0.1 to 1.5 s on a workstation. A two-core runner behind a virus scanner is far slower, and a
# bound that fires there is no finding.
RUN_S = 120.0
BYTES = run.L.CONTROL_MAX_FRAME_BYTES


CLOCK_BAR_MS = 2.0                           # spike S3's, for the engine's 30 Hz beside a program


def lateness_ms(seconds: float) -> list:
    """How late each beat of a 30 Hz clock came, sorted, paced as the engine paces its own."""
    from edubotics_proc import win_timing

    win_timing.apply()
    late, at = [], time.perf_counter()
    for _ in range(int(seconds * 30)):
        at += 1 / 30
        time.sleep(max(0.0, at - time.perf_counter()))
        late.append((time.perf_counter() - at) * 1000)
    return sorted(late)


def java_home():
    """The JDK 21 the tests run on, where there is one; on Windows it is always the pinned one."""
    javac = shutil.which("javac")
    for home in (os.environ.get("JAVA_HOME_21_X64"), os.environ.get("JAVA_HOME"),
                 javac and os.path.dirname(os.path.dirname(os.path.realpath(javac)))):
        with contextlib.suppress(OSError):
            if home and 'JAVA_VERSION="21' in Path(home, "release").read_text(encoding="utf-8"):
                return home
    return None


@functools.cache
def windows_runtime() -> Path:
    """The product's stage in the account's own files, the per-user install's layout, once for the whole test run and
    without the container's entry."""
    root = Path(tempfile.mkdtemp(prefix="Jörg Müller ", dir=os.environ["LOCALAPPDATA"]))
    atexit.register(shutil.rmtree, root, ignore_errors=True)
    done = _stage(root, "")
    if done.returncode:                      # a defect of the launchers costs its own test, not every other one
        STAGE_SAID.append(done.stdout + done.stderr)
        shutil.rmtree(root / "sandbox", ignore_errors=True)
        done = _stage(root, "stage_sandbox.speak_utf8 = lambda program: None; ")
    assert done.returncode == 0, done.stdout + done.stderr
    return root / "sandbox"


STAGE_SAID: list = []                        # why the stage as the product makes it failed (test_sandbox_windows.py)
CONTAINER_SAID: list = []                    # and why the container's registry key could not be taken (…_next_program.py)


def _stage(root: Path, change: str):
    code = (f"import sys; sys.path.insert(0, {str(REPO / 'native' / 'packaging')!r}); import stage_sandbox; {change}"
            "sys.exit(stage_sandbox.main(sys.argv[1:]))")
    return subprocess.run([sys.executable, "-X", "utf8", "-c", code, "--destination", str(root / "sandbox"), "--python",
                           str(Path(sys.executable).parent)], capture_output=True, text=True, errors="replace", timeout=900,
                          env=own_computer.way_out())        # it downloads the pinned Java


@functools.cache
def granted_runtime() -> Path:
    """The same with the container's entry, written once: it goes to every file of the stage."""
    runtime = windows_runtime()
    win_acl.grant_runtime(sandbox.package_sid(), runtime)
    return runtime


@functools.cache
def posix_runtime() -> Path:
    root = Path(tempfile.mkdtemp(prefix="edubotics-sandbox-"))
    atexit.register(shutil.rmtree, root, ignore_errors=True)
    return fake_sandbox.runtime(root / "sandbox", java_home())


@functools.cache
def granted_window_station() -> None:
    """Let containers onto this process's window station when it is not a person's (see the module docstring)."""
    folder = str(REPO / "native" / "spikes" / "windows" / "sandbox")
    if folder not in sys.path:
        sys.path.insert(0, folder)
    import eb_spike_sandbox

    winsta = eb_spike_sandbox.load("winsta")
    # Every right on both, so that what is refused all the same (clipboard, hook, atoms) is refused by the job.
    winsta.GRANT_RIGHTS = {"station": 0x2037F, "desktop": 0x201FF}
    facts = winsta.facts()
    if not facts["interactive"]:
        grant = winsta.Grant(facts)
        granted, detail = grant.apply()
        atexit.register(grant.undo)
        assert granted, detail


class Program:
    """One start on the broker's control pipe and the robot at the end of its data pipe."""

    def __init__(self, rig: "Rig", files: dict, language: str = "python", breakpoints=None, answers=None, pipe=None,
                 **frame) -> None:
        self.rig, self.token, self.run_id = rig, secrets.token_hex(16), "lauf-" + secrets.token_hex(3)
        self.events: list = []
        self.calls: list = []                # (method, arguments) of every frame the robot got
        self.arrived = threading.Condition()
        self._answers = answers or {}
        self._over = threading.Event()
        self.listener, self.pipe = pipe or product.code_transport.listen_for_run(rig.container.sid, 5)
        self.listener.settimeout(0.1)
        self._threads = [threading.Thread(target=self._be_the_robot, daemon=True)]
        self.started_at = time.monotonic()
        self.conn = rig.connect()
        self.conn_says({"ev": "start", "run_id": self.run_id, "token": self.token, "language": language, "files": files,
                        "breakpoints": breakpoints or {}, "rpc_pipe": self.pipe, **frame})
        self._threads.append(threading.Thread(target=self._listen, daemon=True))
        for thread in self._threads:
            thread.start()

    def conn_says(self, frame: dict) -> None:
        product.supervisor.write_frame(self.conn, frame, BYTES)

    def _listen(self) -> None:
        with contextlib.suppress(OSError, product.supervisor.FrameError):
            while (event := product.supervisor.read_frame(self.conn, BYTES, should_continue=lambda: True)) is not None:
                self._note(self.events, (time.monotonic(), event))
        self._over.set()

    def _note(self, where: list, what) -> None:
        with self.arrived:
            where.append(what)
            self.arrived.notify_all()

    def _be_the_robot(self) -> None:
        while not self._over.is_set():
            try:
                conn, _ = self.listener.accept()
            except TimeoutError:
                continue
            except OSError:
                return
            threading.Thread(target=self._serve, args=(conn,), daemon=True).start()

    def _serve(self, conn) -> None:
        with contextlib.suppress(OSError, product.supervisor.FrameError):
            while (frame := product.supervisor.read_frame(conn, BYTES, should_continue=lambda: not self._over.is_set())):
                self._note(self.calls, (frame["m"], frame["a"]))
                answer = self._answers.get(frame["m"])
                product.supervisor.write_frame(conn, {"id": frame["id"], "ok": True,
                                                      "r": answer(*frame["a"]) if answer else None}, BYTES)
        conn.close()

    # ── what a test asks ────────────────────────────────────────────────────

    def until(self, found, seconds: float = RUN_S):
        """The first true answer of ``found()``, asked again whenever something arrived."""
        end = time.monotonic() + seconds
        with self.arrived:
            while not (answer := found()):
                assert self.arrived.wait(max(0.0, end - time.monotonic())) or found(), self.story()
        return answer

    def line(self, text: str) -> float:
        """Wait for one line of output; answer when it came."""
        return self.until(lambda: next((at for at, event in list(self.events) if event["ev"] == "stdout"
                                        and text in event["lines"]), None))

    def called(self, method: str):
        return self.until(lambda: next(((m, a) for m, a in list(self.calls) if m == method), None))[1]

    def wait(self, seconds: float = RUN_S) -> "Program":
        assert self._over.wait(seconds), "the run does not end: " + self.story()
        self.close()
        return self

    def close(self) -> None:
        self.conn.close()
        self._over.wait(RUN_S)
        self.listener.close()

    @property
    def said(self) -> list:
        return [line for _, event in self.events if event["ev"] == "stdout" for line in event["lines"]]

    @property
    def errors(self) -> list:
        return [line for _, event in self.events if event["ev"] == "stderr" for line in event["lines"]]

    @property
    def end(self) -> dict:
        """The last event, without the run's name."""
        assert self.events, "nothing came"
        return {key: value for key, value in self.events[-1][1].items() if key != "run_id"}

    @property
    def report(self):
        """What the program's launcher reported of its end (``__exit``)."""
        return next((arguments[0] for method, arguments in self.calls if method == "__exit"), None)

    def story(self) -> str:
        return f"events {[event for _, event in self.events]!r}; calls {self.calls!r}"


class Clearing:
    """What an ended program left is cleared away no sooner than the test says: a disk that takes its time."""

    def __init__(self, monkeypatch) -> None:
        self.began, self.may_end = threading.Event(), threading.Event()
        throw_away = run_folder.throw_away

        def held(folder):
            self.began.set()
            assert self.may_end.wait(RUN_S)
            return throw_away(folder)
        monkeypatch.setattr(run_folder, "throw_away", held)


class Rig:
    """The broker, serving in this process."""

    def __init__(self, container, runtime: Path) -> None:
        self.container, self.runtime = container, runtime
        self.of_before = self._moved_away()  # locked against its owner on purpose, by a test: an administrator's to remove
        self.address = "\\\\.\\pipe\\edubotics-test-" + secrets.token_hex(16)
        self.broker = product.Broker(container, product.Runtime(str(runtime)), self.address)
        self.broker.bind()
        self._thread = threading.Thread(target=self.broker.serve_forever, daemon=True, name="broker")
        self._thread.start()

    def connect(self):
        return product.code_transport.connect(self.address, 10.0)

    def ask(self, frame: dict) -> dict:
        """One request on a connection of its own, as the robot tier sends its „Stopp"."""
        conn = self.connect()
        try:
            product.supervisor.write_frame(conn, frame, BYTES)
            return product.supervisor.read_frame(conn, BYTES, timeout_s=RUN_S)
        finally:
            conn.close()

    def start(self, files, language: str = "python", **more) -> Program:
        if isinstance(files, str):
            files = {"main.py" if language == "python" else "Main.java": files}
        return Program(self, files, language, **more)

    def run(self, files, language: str = "python", **more) -> Program:
        return self.start(files, language, **more).wait()

    def folder(self) -> list:
        """What a program left in the container's folder, and what was moved away and is still there."""
        return sorted([entry for entry in os.listdir(self.container.folder)
                       if entry not in ("Temp", "INetCache", "INetCookies", "INetHistory")]     # what Windows puts there
                      + [entry for entry in self._moved_away() if entry not in self.of_before])

    def _moved_away(self) -> list:
        parent, name = os.path.split(os.path.dirname(self.container.folder))
        return [entry for entry in os.listdir(parent) if entry.startswith(name + "-")]

    def close(self) -> None:
        self.broker.shutdown()
        self._thread.join(RUN_S)
        self.broker.cleaned_up()
        assert not self._thread.is_alive()
        for thread in threading.enumerate():     # one that woke late would close its pipe in the next test's model
            if thread.name in ("control-conn", "start-conn-watch"):
                thread.join(RUN_S)
                assert not thread.is_alive(), f"{thread.name} never ends"


@contextlib.contextmanager
def rig(monkeypatch, folder: Path):
    """A rig on this platform; on any but Windows with ``.kernel``, the model of its pipes."""
    kernel = None
    if WINDOWS:
        granted_window_station()
        try:
            win_spawn.open_container()
        except OSError as error:             # its registry key cannot be taken: a red of its own, not of every other test
            CONTAINER_SAID.append(repr(error))
            monkeypatch.setattr(win_acl, "take_its_registry", lambda user: None)
        container, runtime = win_spawn.open_container(), granted_runtime()
    else:
        kernel = fake_sandbox.install(monkeypatch, product, str(
            folder / "Local" / "Packages" / sandbox.CONTAINER_NAME.lower() / "AC"))
        container, runtime = win_spawn.open_container(), posix_runtime()
    made = Rig(container, runtime)
    made.kernel = kernel
    try:
        yield made
    finally:
        made.close()
        product.code_transport._api.cache_clear()
        assert kernel is None or kernel.misuse == [], f"what the model of the pipes objects to: {kernel.misuse}"
