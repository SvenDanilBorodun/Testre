# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The last lines of a native process (spec C, C4-05, C4-07). The standard library only.

The log sink writes from a daemon thread (``edubotics_runtime.logger``), so a process that returns from ``main()`` loses
what is still queued, and one that ends while the writer holds ``stderr``'s lock aborts. ``drain`` waits until nothing
is pending, ``WITHIN_S`` at most: longer only when nobody reads its stderr. ``end_now`` ends the process after it.
"""

from __future__ import annotations

import os
import queue
import sys
import threading
import time

WITHIN_S = 2.0
POLL_S = 0.01
KEPT = 2000              # writes: as many as the logger keeps
if sys.platform == "win32":
    import ctypes

    _terminate = ctypes.WinDLL("kernel32").TerminateProcess      # looked up now: that takes the loader's lock as well
    _terminate.argtypes = (ctypes.c_void_p, ctypes.c_uint)
else:
    _terminate = None


def end_now(code: int) -> None:
    """End this process, whatever its threads are doing, and run nothing on the way. ``os._exit`` is Windows' ExitProcess,
    which waits for the loader's lock and for each DLL's own end, for good when a thread hangs in there; Microsoft: „if you
    do not know the state of all threads in your process, it is better to call TerminateProcess“."""
    if _terminate is not None:
        _terminate(-1, code)                     # the pseudo handle of this process
    os._exit(code)


class Aside:
    """A text stream whose reader may be dead, or live and read nothing: ``write`` never waits and never fails. A thread of
    its own hands the text on; what does not fit is gone."""

    def __init__(self, stream) -> None:
        self._stream = stream
        self._kept: queue.Queue = queue.Queue(KEPT)
        if stream is not None:                   # a ``pythonw`` process has none
            threading.Thread(target=self._hand_on, daemon=True, name="stderr").start()

    def write(self, text: str) -> int:
        if self._stream is not None:
            try:
                self._kept.put_nowait(text)
            except queue.Full:
                pass
        return len(text)

    def flush(self) -> None:
        pass

    def pending(self) -> int:
        """What is not handed on yet, the text in the thread's hands included."""
        return self._kept.unfinished_tasks

    def _hand_on(self) -> None:
        while True:
            text = self._kept.get()
            try:
                self._stream.write(text)
                self._stream.flush()
            except (OSError, ValueError):        # the reader is gone, or the stream closed
                pass
            self._kept.task_done()

    def __getattr__(self, name: str):
        return getattr(self._stream, name)


def drain(pending, within_s: float = WITHIN_S) -> None:
    """Wait until ``pending()`` is 0 (``SINK.pending``)."""
    end = time.monotonic() + within_s
    while pending() and time.monotonic() < end:
        time.sleep(POLL_S)
