# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The Daten sidecar under the robot tier (spec C, C4-05c; Appendix 4 B1.1).

Under ROS the bringup launch started the sidecar (``physical_ai_server.daten.http_server``), respawned it 2 s after an
exit and stopped it; the native app has no launch file, so the robot tier owns it. ``bootstrap.boot`` builds a
``SidecarSupervisor`` and starts it before the node file is imported, and stops it in the ``finally`` around the
node's ``main()``:

* start: ``child_argv()`` - this module as the child, the tier's pid (``--parent-pid``) and ``--host 127.0.0.1
  --port 0 --native``, behind the tier (on POSIX the launch's own ``nice -n 10`` prefix, on Windows the normal class: a
  student waits for „Daten“, and below normal it did not even start beside an update and a video within 120 s) - through ``spawn_child``, the internal secret its first stdin line and the tier's link-token secret its
  second (``link_tokens.secret_line``, the same for every child, so a link the node minted verifies across a
  respawn) and the student's Hugging Face token its third (``hf_token_store``'s memory slot, C5-06; empty without
  one, and written again after every change), in the tier's own environment (the ``HF_*`` names the station handed
  down, F-20) and in the tier's
  kill-on-close Job. ``child_main`` is that process: on POSIX a parent watch (``_watch_parent``), then
  ``bootstrap.install(with_shim=False)`` puts the server package on its import path and no ROS name (the product
  interpreter's own path names only the engine), then today's ``http_server.main`` runs; a module it cannot load is
  one English line on stderr and ``EXIT_UNLOADABLE``, never a traceback.
* ready: its first stdout line is ``READY <port>``, and the station hears ``port {name: "daten", port, code: null}``.
  A child whose first line is anything else, or that says nothing within ``READY_TIMEOUT_S``, is ended.
* respawn: after an exit the station hears ``port {name: "daten", port: null, code}``, and the next child starts
  ``RESPAWN_DELAY_S`` (the launch's ``respawn_delay``) after it - ``UNAVAILABLE_RETRY_S`` after a child that never
  said ``READY`` (``code: "sidecar_unavailable"``), each delay waited out by the monotonic clock
  (``_wait_for_stop``). The ``BURST_EXITS``-th exit inside ``BURST_WINDOW_S`` (a failed start is an exit too) waits ``PAUSE_S`` instead, and the count starts again after the
  pause. One German ``[FEHLER]`` line (``texts_de.SIDECAR_PAUSED_DE``) per crash loop: written at its first pause,
  again only after a child that said ``READY`` stayed up ``STABLE_S``; every exit has its English line.
* stop: terminate, ``STOP_GRACE_S`` (the launch's ``sigterm_timeout``), then kill; nothing starts afterwards and the
  station hears nothing more (the tier's own end ends every port it reported). A tier that dies without its stop
  takes the child along through its kill-on-close Job on Windows; on POSIX the child's parent watch sees it
  re-parented within ``PARENT_POLL_S`` and stops the server, or ends the process after ``ORPHAN_EXIT_S``.

The child's other lines go into the tier's log under ``daten_sidecar``, read as text with universal newlines, so
without their end (``\\n`` or Windows' ``\\r\\n``). The supervisor takes the internal secret the tier's entry point
read (``__main__``, which exits 2 before the boot without one) and is never built without one: the sidecar never
serves without it; nor without the link-token secret ``bootstrap.boot`` made. No log line holds either secret or the
token: a failed start logs the error's type alone.
"""

from __future__ import annotations

import _thread
import collections
import io
import os
import re
import signal
import subprocess
import sys
import threading
import time

from edubotics_proc import crash_report, net_trust, spawn
from edubotics_runtime.logger import Logger

NAME = "daten"
UNAVAILABLE = "sidecar_unavailable"
CHILD_MODULE = "edubotics_robot.sidecar"
CHILD_ARGS = ("--host", "127.0.0.1", "--port", "0", "--native")
LOW_PRIORITY = ("nice", "-n", "10")   # POSIX: the launch's prefix, set before exec, so every thread inherits it
RESPAWN_DELAY_S = 2.0          # the launch's respawn_delay
UNAVAILABLE_RETRY_S = 30.0     # after a child that never said READY (Appendix 4 B1.1)
BURST_EXITS = 3                # this many exits inside BURST_WINDOW_S ...
BURST_WINDOW_S = 60.0
PAUSE_S = 30.0                 # ... wait this long
STABLE_S = 60.0                # a child up this long after its READY ends a crash loop: the next one has its [FEHLER]
STOP_GRACE_S = 3.0             # the launch's sigterm_timeout: terminate, then kill
# READY came 0.20-0.24 s after the start on a workstation, 0.38-0.55 s with its CPUs oversubscribed twice. The slowest
# runner is unmeasured (Windows): the bound is the one the robot tier's own start has in its tests.
READY_TIMEOUT_S = 120.0
KILL_WAIT_S = 10.0             # a killed child's exit was seen 3 ms later; bounded, so no stop holds the tier's exit
PUMP_JOIN_S = 10.0             # a pump reaches the end of its pipe when the child exits
LINE_MAX = 64 * 1024           # a longer line arrives in pieces
PARENT_POLL_S = 0.5            # how often the child looks for its tier (download_worker's POLL_S)
ORPHAN_EXIT_S = 10.0           # the interrupted server's own stop: within its 0.5 s poll; then the child ends itself
EXIT_ORPHANED = 3              # download_worker's exit for the same reason
EXIT_UNLOADABLE = 4            # a module the sidecar needs cannot be loaded
_READY = re.compile(r"READY ([1-9][0-9]{0,4})")
_LOGGER = Logger("edubotics_robot")
_CHILD_LOGGER = Logger("daten_sidecar")


def child_argv() -> list[str]:
    """The sidecar's command line: this module as the child, this tier's pid, on loopback, a port the system
    chooses, native mode, on POSIX behind its ``nice`` (on Windows ``spawn_child`` sets the class)."""
    prefix = [] if sys.platform == "win32" else list(LOW_PRIORITY)
    return prefix + spawn.python_argv("-m", CHILD_MODULE, "--parent-pid", str(os.getpid()), *CHILD_ARGS)


def child_main(argv) -> int:
    """The sidecar process: a watch on POSIX holds it to ``--parent-pid <tier>`` (without the option, to its parent at
    its start), the server package on its import path and no ROS name (``bootstrap.install``, the one function that
    sets the path), then today's ``http_server.main`` with the rest of ``argv``."""
    crash_report.keep_memory_out()                        # the videos of a recording
    net_trust.trust_the_system_store()                    # the sidecar reads the Hub
    argv = list(argv)
    parent = os.getppid()
    if argv[:1] == ["--parent-pid"]:
        parent = int(argv[1])
        del argv[:2]
    if os.name == "posix":            # Windows re-parents no orphan; the tier's kill-on-close Job ends the child
        # Python keeps a SIGINT the tier ignored (a job a non-interactive shell put in the background), and the
        # watch's interrupt_main would then do nothing: Python's own handler again, the one the launch's SIGINT took.
        signal.signal(signal.SIGINT, signal.default_int_handler)
        threading.Thread(target=_watch_parent, args=(parent,), daemon=True, name="daten-parent").start()
    from edubotics_robot import bootstrap

    bootstrap.install(with_shim=False)
    try:
        from physical_ai_server.daten import http_server

        return http_server.main(argv)
    except ImportError as error:
        # One line, no traceback: the supervisor tries again every UNAVAILABLE_RETRY_S, and each try's traceback
        # went into the tier's log.
        print(f"[daten-sidecar] refusing to start: a module it needs cannot be loaded ({type(error).__name__}: "
              f"{error})", file=sys.stderr, flush=True)
        return EXIT_UNLOADABLE


def _watch_parent(parent, poll_s=PARENT_POLL_S) -> None:
    """End the sidecar once ``parent``, its tier, is gone without the stop: POSIX re-parents an orphan, so
    ``os.getppid()`` changes (``download_worker``'s watch). Interrupt the main thread - the KeyboardInterrupt path of
    ``http_server.main`` that the launch's SIGINT took: ``serve_forever`` ends, the socket closes - and end the
    process with ``EXIT_ORPHANED`` should that not have ended it within ``ORPHAN_EXIT_S``."""
    while True:
        time.sleep(poll_s)
        if os.getppid() != parent:
            break
    _thread.interrupt_main()
    time.sleep(ORPHAN_EXIT_S)
    os._exit(EXIT_ORPHANED)


class _Child:
    """One started sidecar: its process, what its first stdout line said, its two pumps."""

    def __init__(self, process) -> None:
        self.process = process
        self.first = None                   # the first stdout line, None until one arrived
        self.port = None                    # the port its READY named
        self.ready_at = None                # when that READY was read
        self.decided = threading.Event()    # the first line arrived, or stdout ended without one
        self.pumps = []


class SidecarSupervisor:
    """Starts, watches, respawns and stops the Daten sidecar (the module docstring). ``argv`` replaces
    ``child_argv()``; ``link_secret`` is the tier's link-token secret (32 bytes)."""

    def __init__(self, control, internal_secret, argv=None, *, link_secret=None) -> None:
        from physical_ai_server.data_processing import hf_token_store  # after bootstrap.install(): the package's path
        from physical_ai_server.daten import link_tokens, texts_de

        if not isinstance(internal_secret, str) or not internal_secret:
            raise ValueError("the Daten sidecar needs the internal secret")
        if type(link_secret) is not bytes or len(link_secret) != link_tokens.SECRET_BYTES:
            raise ValueError("the Daten sidecar needs the link-token secret")
        self._control = control
        self._secret = internal_secret
        self._link_line = link_tokens.secret_line(link_secret)
        self._argv = list(child_argv() if argv is None else argv)
        self._paused_de = texts_de.SIDECAR_PAUSED_DE
        self._lock = threading.Lock()                     # the current child, and the stop, change under it
        self._stopping = threading.Event()
        self._child = None
        self._thread = None
        self._exits = collections.deque()
        self._loop_reported = False                       # this crash loop's [FEHLER] line is written
        self._token_now = hf_token_store.read
        hf_token_store.follow(self._hand_over)

    def start(self) -> None:
        """Start the first child now (before the node file is imported) and watch it from a thread of its own."""
        child = self._launch()
        self._thread = threading.Thread(target=self._supervise, args=(child,), daemon=True, name="daten-sidecar")
        self._thread.start()

    def stop(self) -> None:
        """End the child and start no other; returns when the watching thread has logged the child's last lines
        (bounded: the child is gone by then, and its pipes end with it)."""
        with self._lock:
            self._stopping.set()
            child = self._child
        if child is not None:
            _end(child.process)
        if self._thread is not None:
            self._thread.join(PUMP_JOIN_S)

    def _launch(self):
        """A started child, or None: the stop came first, or the start failed (logged)."""
        with self._lock:
            if self._stopping.is_set():
                return None
            try:
                lines = [self._secret, self._link_line, self._token_now() or ""]
                process = spawn.spawn_child(self._argv, stdin_lines=lines, priority=spawn.NORMAL, keep_stdin=True)
            except Exception as error:  # noqa: BLE001 - however a start fails, Daten never takes the tier down
                # the type alone: a message may quote the secret (a UnicodeEncodeError holds the whole line)
                _LOGGER.error(f"the Daten sidecar could not be started: {type(error).__name__}")
                return None
            child = _Child(process)
            child.pumps = [threading.Thread(target=self._read_stdout, args=(child,), daemon=True),
                           threading.Thread(target=self._read_stderr, args=(child,), daemon=True)]
            for pump in child.pumps:
                pump.start()
            self._child = child
        return child

    def _hand_over(self, token) -> None:
        """The student's token changed: tell the child. One being started right now is told too: ``_launch`` read the
        token under the lock and is waited for here."""
        with self._lock:
            child = self._child
        if child is not None:
            try:
                child.process.stdin.write(f"{token or ''}\n".encode("ascii"))
                child.process.stdin.flush()
            except (OSError, ValueError):                 # it has ended; the next one starts with the token of then
                pass

    def _supervise(self, child) -> None:
        while True:
            if child is not None:
                self._watch(child)
            if self._stopping.is_set():
                return
            if self._wait_for_stop(self._after_exit(child)):
                return
            child = self._launch()
            if child is None and self._stopping.is_set():
                return

    def _wait_for_stop(self, delay) -> bool:
        """Wait ``delay`` seconds by the monotonic clock, never fewer (a timed wait returns up to a clock tick early
        on Windows: 0.4995 s for 0.5 s); True as soon as the stop began."""
        deadline = time.monotonic() + delay
        while (remaining := deadline - time.monotonic()) > 0:
            if self._stopping.wait(remaining):
                return True
        return False

    def _watch(self, child) -> None:
        """Until the child has exited: its READY reported; a child that says anything else first, nothing in time,
        or ends its stdout and lives on, ended."""
        decided = child.decided.wait(READY_TIMEOUT_S)
        if child.port is not None:
            if not self._stopping.is_set():
                _LOGGER.info(f"the Daten sidecar listens on 127.0.0.1:{child.port}")
                self._control.send("port", name=NAME, port=child.port, code=None)
        else:
            if not decided:
                _LOGGER.error(f"the Daten sidecar said no READY <port> within {READY_TIMEOUT_S:g} s; it is ended")
            elif child.first is not None:
                _LOGGER.error(f"the Daten sidecar's first line is not READY <port>: {child.first[:200]!r}; "
                              "it is ended")
            if child.process.poll() is None:
                _end(child.process)
        child.process.wait()
        for pump in child.pumps:
            pump.join(PUMP_JOIN_S)
        for stream in (child.process.stdout, child.process.stderr, child.process.stdin):
            try:
                stream.close()
            except OSError:                               # a line the child did not live to read
                pass

    def _after_exit(self, child) -> float:
        """Tell the station the port is gone and answer how long to wait before the next start."""
        ready = child is not None and child.port is not None
        now = time.monotonic()
        if ready and child.ready_at is not None and now - child.ready_at >= STABLE_S:
            self._loop_reported = False                   # it stayed up: a crash loop after it is a new one
        self._exits.append(now)
        while now - self._exits[0] > BURST_WINDOW_S:
            self._exits.popleft()
        if len(self._exits) >= BURST_EXITS:
            self._exits.clear()
            delay = PAUSE_S
            if not self._loop_reported:
                self._loop_reported = True
                _LOGGER.error(f"[FEHLER] {self._paused_de}")
        else:
            delay = RESPAWN_DELAY_S if ready else UNAVAILABLE_RETRY_S
        code = None if child is None else child.process.returncode
        _LOGGER.warning(f"the Daten sidecar ended (exit code {code}); the next start in {delay:g} s")
        self._control.send("port", name=NAME, port=None, code=None if ready else UNAVAILABLE)
        return delay

    def _read_stdout(self, child) -> None:
        lines = _lines(child.process.stdout)
        for line in lines:
            match = _READY.fullmatch(line)
            child.first = line
            child.port = int(match.group(1)) if match and int(match.group(1)) <= 65535 else None
            child.ready_at = time.monotonic() if child.port is not None else None
            break
        child.decided.set()
        for line in lines:
            _CHILD_LOGGER.info(line)

    def _read_stderr(self, child) -> None:
        for line in _lines(child.process.stderr):
            _CHILD_LOGGER.warning(line)


def _lines(stream):
    """The lines of a child's binary ``stream`` without their end: read as text with universal newlines, which take
    ``\\n``, Windows' ``\\r\\n`` and ``\\r`` alike (the line-end rule)."""
    text = io.TextIOWrapper(stream, encoding="utf-8", errors="replace")
    while True:
        line = text.readline(LINE_MAX)
        if not line:
            return
        yield line.removesuffix("\n")


def _end(process) -> None:
    """Terminate ``process``, wait ``STOP_GRACE_S``, then kill it and wait ``KILL_WAIT_S``."""
    process.terminate()
    try:
        process.wait(STOP_GRACE_S)
        return
    except subprocess.TimeoutExpired:
        pass
    process.kill()
    try:
        process.wait(KILL_WAIT_S)
    except subprocess.TimeoutExpired:
        _LOGGER.error(f"the Daten sidecar (pid {process.pid}) did not end within {KILL_WAIT_S:g} s of its kill")


if __name__ == "__main__":
    sys.exit(child_main(sys.argv[1:]))
