# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""``python -X utf8 -I -m edubotics_robot --control <n>``: the robot tier (spec C, C4-05; Appendix 4 B1).

It runs in the environment its parent handed it and refuses to start, in English, when that lacks a name of
``bootstrap.REQUIRED_ENVIRONMENT`` (exit 2, also for a bad command line), when ``--control`` names no end of a
control channel (exit 3), or when the first line of its stdin is no internal secret (exit 2; C4-06). Then
``win_timing.apply()``, the internal HTTP server (``internal_http``: the rosbridge subset and the MJPEG source,
whose port the ``ready`` event carries as ``internal_port``; it answers 503 until the node's ``rclpy.init()``) and
``bootstrap.boot``, which hands the same secret to the Daten sidecar (C4-05c; the stdin is read here alone, its second
line is the cameras' preamble of C4-10, and without one no camera is taken):
today's node runs unchanged on the compatibility runtime until its control channel says ``shutdown`` or ends; the
server stops after it (every client is closed). The runtime's log sink writes from a thread of its own, so before
the exit the tier waits until it has written every line (``edubotics_proc.log_drain``) - the node's last lines, its
``finally`` block's, reach the parent. Threads of the bridge may say something after that, so it leaves by ``log_drain.End``.
Exit 5 when the internal HTTP server's listener ended (``InternalServer._watch``): the tier then ends by itself the way
``shutdown`` ends it, the running recording included. Exit 0 when the node's ``main()`` returned, and when the station's stop landed while the node was being built:
the exception left ``main()`` before the ``try`` whose ``finally`` tears the node down, the statement after
``executor.add_node(node)`` (``_stopped_while_building``; ``main()`` judges a stop during ``spin()`` itself); then
the processes the half-built node started are ended first, since its ``finally`` never ran. Any other exception
out of ``main()``, a failure in that ``finally`` after the stop included, ends the tier with its traceback
(exit 1). A station that is gone before the tier checked its end of the channel is refused like any end that is
no channel's (exit 3) where the platform reports the peer gone (macOS); on Linux the end still names its peer,
the tier starts, and the stop lands while it builds the node.

Everything runs inside ``main()``. The server package's ``multiprocessing`` spawn workers never re-run this module
(``multiprocessing.spawn`` skips a package's ``__main__``) and inherit ``-X utf8 -I``
(``subprocess._args_from_interpreter_flags``).
"""

from __future__ import annotations

from edubotics_proc import log_drain

END = log_drain.End() if __name__ == "__main__" else None      # before the other imports

import argparse
import ast
import inspect
import multiprocessing
import os
import sys
import textwrap

from edubotics_proc import crash_report, net_trust, win_timing
from edubotics_proc.channel import ChannelError
from edubotics_robot import bootstrap
from edubotics_robot.control import Control
from edubotics_runtime.logger import SINK, Logger

EXIT_REFUSED = 2
EXIT_BAD_CONTROL = 3
EXIT_NOT_REACHABLE = 5
CHILD_END_S = 2.0          # a terminated spawn child ended within 0.05 s, starting or running (macOS, 20 each)
_LOGGER = Logger("edubotics_robot")


def _refuse(code: int, text: str) -> int:
    print(f"edubotics_robot: refusing to start: {text}", file=sys.stderr, flush=True)
    return code


def _drain_log() -> None:
    log_drain.drain(SINK.pending)


def _left_main_before_its_teardown(error: BaseException) -> bool:
    """``error`` passed through the node file's ``main()`` at a statement before the ``try`` that holds
    ``executor.spin()`` and whose ``finally`` tears the node down: the node never had its executor
    (``executor.add_node(node)`` is the statement before that ``try``). Read from the traceback and the source of
    ``main()``, so no timing decides it; a ``main()`` without that ``try`` answers False (the failure stands)."""
    from physical_ai_server import physical_ai_server as node_file

    code = node_file.main.__code__
    lines = [entry.tb_lineno for entry in _traceback_entries(error) if entry.tb_frame.f_code is code]
    if not lines:
        return False
    source, first = inspect.getsourcelines(node_file.main)
    tree = ast.parse(textwrap.dedent("".join(source)))
    starts = [node.lineno for node in ast.walk(tree) if isinstance(node, ast.Try) and node.finalbody
              and any(isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute) and call.func.attr == "spin"
                      for statement in node.body for call in ast.walk(statement))]
    return len(starts) == 1 and lines[-1] < first + starts[0] - 1


def _traceback_entries(error: BaseException):
    entry = error.__traceback__
    while entry is not None:
        yield entry
        entry = entry.tb_next


def _stopped_while_building(error: BaseException, control: Control) -> bool:
    """``error`` out of the boot is the station's stop landing while the node was being built: the station asked
    for it, the exception left the node file's ``main()`` before its teardown's ``try``
    (``_left_main_before_its_teardown``), the default context is down, and ``error`` is rclpy's refusal to build
    on such a context - one of ``ros_shutdown.ended_by_shutdown``'s types (an ``RCLError`` from a timer, a guard
    condition or the executor) or the node constructor's ``NotInitializedException``. Every other failure stays
    one: a parameter file rcl refuses also leaves the context down with an ``RCLError``, but no stop was asked
    for; an ``RCLError`` in the node's ``finally`` after a stop comes from inside that ``try``."""
    if not control.stopped.is_set() or not _left_main_before_its_teardown(error):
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
    parser.add_argument("--arm-link", type=int,
                        help="the inherited end of the pipe to this tier's arm link, which lives as long as this process "
                             "holds it (the arm bridge; without one the tier has no arm)")
    parser.add_argument("--asked-for", action="store_true",
                        help="a student's click brought this tier up, not the end of the one before: a limp arm comes under "
                             "power by itself")
    args = parser.parse_args(argv)
    missing = bootstrap.missing_environment(os.environ)
    if missing:
        return _refuse(EXIT_REFUSED, "the parent did not hand over " + "; ".join(
            f"{name} ({bootstrap.REQUIRED_ENVIRONMENT[name]})" for name in missing))
    try:
        control = Control.from_handle(args.control)
    except ChannelError as error:
        return _refuse(EXIT_BAD_CONTROL, f"--control {args.control}: {error}")
    crash_report.keep_memory_out()
    net_trust.trust_the_system_store()
    from edubotics_robot import internal_http             # aiohttp makes its TLS contexts when it is imported

    try:
        secret = internal_http.read_secret(sys.stdin.buffer)
    except (AttributeError, ValueError) as error:          # AttributeError: no stdin at all
        return _refuse(EXIT_REFUSED, f"the parent did not hand over the internal secret on stdin ({error})")
    try:
        preamble = internal_http.read_secret(sys.stdin.buffer)
    except ValueError:
        preamble = None
    win_timing.apply()
    server = internal_http.InternalServer(secret, end_tier=control.end_tier)
    control.ready_fields["internal_port"] = server.start()
    try:
        bootstrap.boot(control, internal_secret=secret, arm_link=args.arm_link, asked_for=args.asked_for, preamble=preamble)
    except Exception as error:
        if not _stopped_while_building(error, control):
            raise
        _LOGGER.info(f"the station stopped the tier while the node was being built ({type(error).__name__})")
        _end_children()
    else:
        _LOGGER.info("the node's main() returned")
    finally:
        server.stop()
        _drain_log()
    return EXIT_NOT_REACHABLE if server.not_reachable else 0


if __name__ == "__main__":
    END.run(main)
