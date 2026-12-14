# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""``python -X utf8 -I -m edubotics_robot --control <n>``: the robot tier (spec C, C4-05; Appendix 4 B1).

It runs in the environment its parent handed it and refuses to start, in English, when that lacks a name of
``bootstrap.REQUIRED_ENVIRONMENT`` (exit 2, also for a bad command line) or ``--control`` names no end of a control
channel (exit 3). Then ``win_timing.apply()`` and ``bootstrap.boot``: today's node runs unchanged on the
compatibility runtime until its control channel says ``shutdown`` or ends. The runtime's log sink writes from a
thread of its own, so before the exit the tier waits until it has written every line (``LOG_DRAIN_S`` at most:
longer only when nobody reads its stderr) - the node's last lines, its ``finally`` block's, reach the parent.
Exit 0 when the node's ``main()`` returned, and when the station's stop landed before ``main()`` reached
``spin()`` (``_stopped_while_building``: the node's ``main()`` judges a stop during ``spin()`` itself); then the
processes the half-built node started are ended first, since its ``finally`` never ran. Any other exception out
of ``main()`` ends the tier with its traceback (exit 1). A station that is gone before the tier checked its end
of the channel is refused like any end that is no channel's (exit 3) where the platform reports the peer gone
(macOS); on Linux the end still names its peer, the tier starts, and the stop lands while it builds the node.

Everything runs inside ``main()``. The server package's ``multiprocessing`` spawn workers never re-run this module
(``multiprocessing.spawn`` skips a package's ``__main__``) and inherit ``-X utf8 -I``
(``subprocess._args_from_interpreter_flags``).
"""

from __future__ import annotations

import argparse
import multiprocessing
import os
import sys
import time

from edubotics_proc import win_timing
from edubotics_proc.channel import ChannelError
from edubotics_robot import bootstrap
from edubotics_robot.control import Control
from edubotics_runtime.logger import SINK, Logger

EXIT_REFUSED = 2
EXIT_BAD_CONTROL = 3
LOG_DRAIN_S = 2.0
LOG_DRAIN_POLL_S = 0.01
CHILD_END_S = 2.0          # a terminated spawn child ended within 0.05 s, starting or running (macOS, 20 each)
_LOGGER = Logger("edubotics_robot")


def _refuse(code: int, text: str) -> int:
    print(f"edubotics_robot: refusing to start: {text}", file=sys.stderr, flush=True)
    return code


def _drain_log() -> None:
    end = time.monotonic() + LOG_DRAIN_S
    while SINK.pending() and time.monotonic() < end:
        time.sleep(LOG_DRAIN_POLL_S)


def _stopped_while_building(error: BaseException, control: Control) -> bool:
    """``error`` out of the boot is the station's stop landing while the node was being built: the station asked
    for it, the default context is down, and ``error`` is rclpy's refusal to build on such a context - one of
    ``ros_shutdown.ended_by_shutdown``'s types (an ``RCLError`` from a timer, a guard condition or the executor)
    or the node constructor's ``NotInitializedException``. Every other failure stays one: a parameter file rcl
    refuses also leaves the context down with an ``RCLError``, but no stop was asked for."""
    if not control.stopped.is_set():
        return False
    from edubotics_runtime.context import get_default_context
    from edubotics_runtime.errors import NotInitializedException
    from physical_ai_server import ros_shutdown

    return ros_shutdown.ended_by_shutdown(error, get_default_context().ok,
                                          ros_shutdown.shutdown_error_types() + (NotInitializedException,))


def _end_children() -> None:
    """End the processes the half-built node started (its HF worker, a ``multiprocessing`` child) while the
    traceback still holds the node: once it is let go, its queues' finalizers unlink the semaphores a child still
    starting unpickles, and that child printed a ``FileNotFoundError`` traceback."""
    children = multiprocessing.active_children()
    for child in children:
        child.terminate()
    for child in children:
        child.join(CHILD_END_S)
        if child.is_alive():
            child.kill()
            child.join(CHILD_END_S)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="edubotics_robot", description="The EduBotics robot tier.")
    parser.add_argument("--control", type=int, required=True,
                        help="the inherited end of this tier's control channel (a descriptor or a handle)")
    args = parser.parse_args(argv)
    missing = bootstrap.missing_environment(os.environ)
    if missing:
        return _refuse(EXIT_REFUSED, "the parent did not hand over " + "; ".join(
            f"{name} ({bootstrap.REQUIRED_ENVIRONMENT[name]})" for name in missing))
    try:
        control = Control.from_handle(args.control)
    except ChannelError as error:
        return _refuse(EXIT_BAD_CONTROL, f"--control {args.control}: {error}")
    win_timing.apply()
    try:
        bootstrap.boot(control)
    except Exception as error:
        if not _stopped_while_building(error, control):
            raise
        _LOGGER.info(f"the station stopped the tier while the node was being built ({type(error).__name__})")
        _end_children()
    else:
        _LOGGER.info("the node's main() returned")
    finally:
        _drain_log()
    return 0


if __name__ == "__main__":
    sys.exit(main())
