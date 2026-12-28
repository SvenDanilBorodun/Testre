# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The process beside the sandbox (spec C, C6-03): it takes a program from the robot tier, runs it in the container, passes
on what it writes, ends it, and cleans up after it.

    python -X utf8 -I -m edubotics_sandbox.broker --control <n> --runtime <the sandbox's folder>

The station is its parent and starts it with the robot tier. It hands down ``CODE_CONTROL_PIPE``, the name it made up for
this start and gave the robot tier too, and hears once on the control channel (``edubotics_proc.channel``):

    ready {}                       programs can run
    unavailable {message, detail}  this PC gives no container; ``message`` is the German sentence for whoever looks after it. The
                                   broker stays and tells each student so, because the robot tier's own word for a missing broker,
                                   „bitte die Umgebung neu starten", helps against none of the reasons

``shutdown``, or the end of the channel, ends the running program and the broker. When the broker ends in any other way,
Windows ends the program with it: the one handle of its Job Object is the broker's.

**What it does is today's supervisor** (``runner/supervisor.py``: one run at a time, its kill, its breakpoints). Here is only
what Windows does differently: a run is ``run.Run``, and the control socket is a named pipe (``code_transport``) that admits
the user alone.

**Nothing is tried before a program** (``docs/decisions/D-20261228-nothing-is-tried-before-a-program.md``). Nothing starts
without the whole room either (``run.Run``), and there is no lesser one to fall back to. That the wall stands is shown by the
tests on Windows for each version, and on each PC by the installer's check (``self_test``).
"""

from __future__ import annotations

import argparse
import contextlib
import logging
import os
import re
import socket
import sys
import threading
from typing import Optional

from edubotics_proc import channel
from edubotics_sandbox import run_folder, texts_de, win_spawn
from edubotics_sandbox.run import Run, Runtime
from edubotics_sandbox.todays import code_transport, supervisor

CONTROL_CONNECTIONS = 8                      # at a time: a run's own, its kill, its breakpoints, and room
RETRY_S = 0.1                                # a control pipe that has no free place
CLEAN_UP_S = 10.0                            # for the last run, when the broker ends
_DATA_PIPE = re.compile(re.escape(code_transport.PIPE_PREFIX) + r"edubotics-rpc-[0-9a-f]{32}")
_log = logging.getLogger("edubotics_sandbox")


class Broker(supervisor.Supervisor):
    """The control pipe and the one run; see ``supervisor.Supervisor``."""

    def __init__(self, runtime: Runtime, address: str) -> None:
        super().__init__("")
        self.runtime, self.address = runtime, address
        self.container: Optional[win_spawn.Container] = None
        self.clean = False                   # nobody was in the container's folder since it was made

    def make_room(self, tries: int = run_folder.RENEW_TRIES) -> bool:
        """The container, with a folder nobody was in; ``run_folder.renew`` says when there is none to be had. ``OSError`` where this
        PC gives no container."""
        if not self.clean:
            self.container = self.container or win_spawn.open_container()
            self.clean = run_folder.renew(self.container.folder, tries)
        return self.clean

    def bind(self) -> None:
        """Take the control pipe's name, which the station made up for this start alone: ``OSError`` when somebody has it."""
        descriptor = code_transport.CONTROL_PIPE_SDDL.format(user=code_transport.current_user_sid())
        self._listener = code_transport.PipeListener(self.address, descriptor, CONTROL_CONNECTIONS)
        self._listener.settimeout(supervisor._ACCEPT_POLL_S)

    def serve_forever(self) -> None:
        """Take the next connection and nothing else: a pipe keeps no queue of clients, so a broker that is busy here is one
        no „Stopp" reaches."""
        told = False
        while not self._stopping.is_set():
            try:
                conn, _ = self._listener.accept()
            except socket.timeout:
                continue
            except OSError as error:         # every place is taken, or the pipe is broken
                if not told and not self._stopping.is_set():
                    _log.warning("nobody can connect for now: %s", error)
                told = True
                self._stopping.wait(RETRY_S)
                continue
            told = False
            threading.Thread(target=self._serve_connection, args=(conn,), daemon=True, name="control-conn").start()

    def cleaned_up(self) -> None:
        with self._run_lock:
            run = self._run
        if run is not None:
            run.finished.wait(CLEAN_UP_S)

    def _handle_start(self, conn, frame: dict) -> None:
        envelope, reason = supervisor.validate_start(frame)
        pipe = frame.get("rpc_pipe")
        if envelope is not None and not (isinstance(pipe, str) and _DATA_PIPE.fullmatch(pipe)):
            envelope, reason = None, "rpc_pipe"
        if envelope is None:
            _log.error("refused start: %s", reason)
            self._reply(conn, {"ev": "refused", "reason": reason})
            return
        self._serve_run(conn, Run(conn, {**envelope, "rpc_pipe": pipe}, self))

    def _claim_slot(self, run: Run) -> bool:
        """„started" is said before the disk is touched: the robot side waits two seconds for the word."""
        mine = super()._claim_slot(run)
        if mine:
            run.send({"ev": "started"})
        return mine


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="edubotics_sandbox.broker")
    parser.add_argument("--control", type=int, required=True)
    parser.add_argument("--runtime", required=True)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, stream=sys.stderr, format="%(levelname)s %(message)s")
    control = channel.Channel.from_handle(args.control)
    import msvcrt

    # A program that cannot start is this process's to report, not a dialog of Windows on the desktop; children inherit it.
    msvcrt.SetErrorMode(msvcrt.SEM_FAILCRITICALERRORS | msvcrt.SEM_NOGPFAULTERRORBOX | msvcrt.SEM_NOOPENFILEERRORBOX)
    win_spawn.step_back()
    broker = Broker(Runtime(os.path.abspath(args.runtime)), os.environ[code_transport.CONTROL_PIPE_ENV])
    broker.bind()
    says = {"event": "ready"}
    try:
        broker.make_room()
    except OSError as error:
        _log.error("this PC gives no container: %s", error)
        says = {"event": "unavailable", "message": texts_de.NOT_SAFE_DE, "detail": str(error)}
    serving = threading.Thread(target=broker.serve_forever, daemon=True, name="serving")
    serving.start()
    with contextlib.suppress(OSError):       # the station may be gone: the channel's end says that too
        control.send(**says)
    if broker.container is not None:
        run_folder.throw_away(broker.container.folder)              # a dead broker's
    for _ in control.lines():                # „shutdown" is the one thing a station says
        break
    broker.shutdown()
    serving.join()
    broker.cleaned_up()
    return 0


if __name__ == "__main__":
    sys.exit(main())
