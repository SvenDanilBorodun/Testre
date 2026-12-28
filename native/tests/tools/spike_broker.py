# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""SPIKE, never merged. The product's broker, which says on stderr when each step of a start was done. ``how``: ``class`` (the job's priority, whatever runs in it), ``broker`` (its own); nothing: as the product has it."""

import json
import os
import sys
import time


def mark(what: str, **more) -> None:
    sys.stderr.write("MARK " + json.dumps([time.monotonic(), what, more]) + "\n")
    sys.stderr.flush()


def timed(owner, name: str) -> None:
    real = getattr(owner, name)

    def call(*given, **more):
        began = time.monotonic()
        try:
            return real(*given, **more)
        finally:
            mark(name, s=time.monotonic() - began)
    setattr(owner, name, call)


def measured(how: dict):
    from edubotics_sandbox import broker, run, run_folder, win_limits, win_spawn

    if "broker" in how:
        import ctypes

        kernel32 = ctypes.WinDLL("kernel32")
        kernel32.GetCurrentProcess.restype = ctypes.c_void_p
        assert kernel32.SetPriorityClass(ctypes.c_void_p(kernel32.GetCurrentProcess()), how["broker"])
    if "class" in how:
        stands = win_spawn.Job.stands
        win_spawn.Job.stands = lambda job, place: stands(job, how["class"])
    for owner, name in ((run.Run, "_stage"), (run.Run, "_remove"), (run_folder, "renew"), (run_folder, "throw_away"), (win_spawn, "open_container"),
                        (win_spawn, "Job"), (broker.Broker, "bind"), (run.Run, "kill"), (win_spawn.Job, "terminate"), (win_spawn.Contained, "wait")):
        timed(owner, name)
    asks, starts, waits, over = broker.Broker._handle_start, win_spawn.spawn, win_spawn.Contained.wait, set()

    def _handle_start(self, conn, frame):
        mark("asked")
        asks(self, conn, frame)

    def spawn(argv, **more):
        program = os.path.basename(argv[0])
        mark("starts", program=program)
        try:
            made = starts(argv, **more)
        except OSError as error:
            mark("refused", program=program, error=str(error))
            raise
        mark("runs", program=program)
        return made

    def wait(self, timeout=None):
        code = waits(self, timeout)
        if self.pid not in over:
            over.add(self.pid)
            mark("over", program=os.path.basename(self.args[0]), code=code)
        return code

    import ctypes

    def class_of(program):
        kernel32 = ctypes.WinDLL("kernel32")
        kernel32.GetPriorityClass.argtypes = [ctypes.c_void_p]
        return hex(kernel32.GetPriorityClass(program._process))
    kills = run.Run._kill

    def _kill(self, program):
        if program is not None:
            mark("class", now=class_of(program))
        kills(self, program)
    run.Run._kill = _kill
    broker.Broker._handle_start = _handle_start
    win_spawn.spawn, win_spawn.Contained.wait = spawn, wait
    return broker


if __name__ == "__main__":
    began = time.monotonic()
    product = measured(json.loads(sys.argv[1]))
    mark("imported", s=time.monotonic() - began)
    sys.exit(product.main(sys.argv[2:]))
