# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""``python -X utf8 -I -m edubotics_capture --control <n> --pictures <n>``: the capture process (spec C, C4-10; Appendix 4
B1.2). The station starts it with one end of a control channel and the writing end of a pipe for the previews' pictures
(``edubotics_station/capture_adapter.py``), and starts another one whenever it ends.

It says ``state`` once it knows whether it can open cameras (``opencv.check``), and does what ``ops`` lists. ``shutdown`` and
the channel's end give the cameras back and end it, exit 0. It stays when it can open none: the station would only start it
again, and the page has the German reason. Exit 2 for a bad command line, 3 for a number that is no end of a pipe, 7 when a
call into a camera's driver did not come back in ``cameras.HUNG_S`` and no other camera is in use.

The process ends with ``log_drain.end_now``: a thread that hangs in a driver would hold the interpreter's own end.
"""

from __future__ import annotations

import argparse
import json
import queue
import sys
import threading
import time

from edubotics_proc import log_drain, win_timing
from edubotics_proc.channel import Channel, ChannelError
from edubotics_runtime.logger import SINK, Logger

EXIT_REFUSED, EXIT_BAD_PIPE, EXIT_HUNG = 2, 3, 7
GIVE_BACK_S = 2.0                # of supervisor.CAPTURE_END_S; a read of a camera that delivers takes 33 ms
LAST_LINES_S = 0.5
_LOGGER = Logger("edubotics_capture")


def _end(code: int) -> None:
    log_drain.drain(SINK.pending, LAST_LINES_S)
    log_drain.end_now(code)


def _keep_pictures_out_of_error_reports() -> None:
    """Windows adds a program's memory to the report of a crash; this one's holds pictures of a classroom."""
    if sys.platform == "win32":
        import ctypes

        ctypes.WinDLL("kernel32").WerSetFlags(1)             # WER_FAULT_REPORTING_FLAG_NOHEAP


class _Station:
    """The station's end of the control channel. One thread reads it, whatever the others do."""

    def __init__(self, control: Channel) -> None:
        self._control = control
        self.events: queue.SimpleQueue = queue.SimpleQueue()
        self.leaving = threading.Event()
        threading.Thread(target=self._read, daemon=True, name="station").start()

    def send(self, event: str, **fields) -> None:
        try:
            self._control.send(event, **fields)
        except OSError:                          # it is gone: ``_read`` sees that as well
            pass

    def _read(self) -> None:
        for line in self._control.lines():
            try:
                event = json.loads(line)
                name = event["event"]
            except (ValueError, TypeError, KeyError):
                _LOGGER.error("control channel: a line that is no event was skipped")
                continue
            if name == "shutdown":
                break
            self.events.put(event)
        self.leaving.set()
        self.events.put(None)


def main(argv=None, *, cameras=None, verdict=None) -> None:
    """``cameras`` (``cameras.Cameras``) and ``verdict`` are the tests': a PC with cameras of theirs."""
    parser = argparse.ArgumentParser(prog="edubotics_capture", description="The EduBotics capture process.")
    parser.add_argument("--control", type=int, required=True, help="the inherited end of the control channel")
    parser.add_argument("--pictures", type=int, required=True, help="the inherited writing end of the previews' pipe")
    args = parser.parse_args(argv)
    try:
        control, pictures = Channel.from_handle(args.control), writing_end(args.pictures)
    except OSError as error:
        kind = "refusing to start" if isinstance(error, ChannelError) else "refusing to start: no pipe"
        print(f"edubotics_capture: {kind}: {error}", file=sys.stderr, flush=True)
        sys.exit(EXIT_BAD_PIPE)
    _keep_pictures_out_of_error_reports()
    try:
        win_timing.apply()
    except OSError as error:                     # coarser waits, and pictures all the same
        _LOGGER.error(f"the timer's resolution could not be set ({error})")
    station = _Station(control)
    threading.Thread(target=_leave_when_told, args=(station,), daemon=True, name="leave").start()
    from edubotics_capture import backend, opencv
    from edubotics_capture import cameras as _cameras
    from edubotics_capture.ops import Operations

    verdict = verdict or opencv.check()
    (_LOGGER.error if verdict.code else _LOGGER.info)(verdict.why or "cameras can be opened")
    cameras = cameras or _cameras.Cameras(backend.open_source(backend.CAPTURE_BACKEND), backend.plugged)
    station.operations = operations = Operations(station.send, cameras, pictures, verdict)
    threading.Thread(target=_watch_for_hangs, args=(cameras, operations), daemon=True, name="hangs").start()
    while (event := station.events.get()) is not None:
        operations.do(event)
    threading.Event().wait()                     # ``_leave_when_told`` ends the process


def _leave_when_told(station: _Station) -> None:
    station.leaving.wait()
    if (operations := getattr(station, "operations", None)) is not None:
        operations.leave(GIVE_BACK_S)
    _end(0)


def _watch_for_hangs(cameras, operations) -> None:
    from edubotics_capture.cameras import HUNG_S, TICK_S

    while True:
        time.sleep(TICK_S)
        cameras.tick()
        if operations.is_worth_ending():
            _LOGGER.error(f"a call into a camera's driver did not come back within {HUNG_S} s: the process ends, the station "
                          "starts the next one")
            _end(EXIT_HUNG)


def writing_end(number: int):
    """The inherited end of a one-way pipe. ``OSError`` for a number that is none."""
    from multiprocessing import connection

    if sys.platform == "win32":
        import ctypes

        if ctypes.WinDLL("kernel32").GetFileType(ctypes.c_void_p(number)) != 3:              # FILE_TYPE_PIPE
            raise OSError(f"handle {number} is not a pipe")
        return connection.PipeConnection(number, readable=False)
    import os
    import stat

    if not stat.S_ISFIFO(os.fstat(number).st_mode):
        raise OSError(f"fd {number} is not a pipe")
    return connection.Connection(number, readable=False)


if __name__ == "__main__":
    main()
