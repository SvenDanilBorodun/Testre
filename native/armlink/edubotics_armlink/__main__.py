# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The arm-link process (spec B, B14; main spec §8.2).

    python -I -m edubotics_armlink --ipc-handle <int> [--follower auto|<port>] [--leader auto|<port>]
                                   [--log-dir <dir>] [--bench]

The station starts it FIRST with one end of the pre-connected pipe (its handle number in ``--ipc-handle``), then the
robot tier with the other, and closes its own copies. Stdout stays empty; logs are English and rotating under
``--log-dir`` (none: no log file). Exit codes: 0 after ``shutdown()`` (and when the engine's end closes after a
session); 2 bad arguments; 3 the handle is not a usable pipe end; 4 no valid ``I_HELLO`` within
``IPC_HELLO_WAIT_S`` (120 s), a begun frame not completed within 2.0 s, or a frame beyond the IPC bound. Anything
else is a crash; the board then latches by mode within 1.0 s and holds.

**Order** (revision 10, C3): ``sys.setswitchinterval(SWITCH_INTERVAL_S)`` (1 ms; CPython's 5 ms default lets the
board reader and the IPC threads hold the GIL across a relay tick) is the first thing ``main`` does, before any
thread starts; then the Windows power-throttling opt-out and the fine clock (no-op elsewhere), the handle, discovery, the threads.
**Never below 1 ms.** Windows waits for Python's lock in whole milliseconds, so half a one is none: every thread that
wanted the lock asked again without a pause and filled a processor; tied to two of them such a program stood still up to
0.77 s, a hundred times in two minutes (C4-12b).

**Threads**: the board reader (the transport's), the IPC reader (``poll`` + ``recv_bytes``; a heartbeat goes to the
board on this thread at once), the request worker (one request at a time: a request waiting for the board never
holds back a heartbeat), the relay (MMCSS „Pro Audio" on Windows; its tick ``RELAY_TICK``), ONE outbound sender,
the supervisor (a failed follower searched for every 2.0 s, a missing leader scanned for: seconds at a time) and the
look (a leader that nobody reads asked for its port every 2.0 s, whoever searches). The main thread runs the timers every ``POLL_S`` and ends the process with the code ``poll`` names; ``os._exit`` after the logs are
flushed, because a reader blocked on a half frame cannot be woken.
"""

from __future__ import annotations

import argparse
import logging
import logging.handlers
import os
import sys
import threading

SWITCH_INTERVAL_S = 0.001
POLL_S = 0.01
SUPERVISE_S = 0.1
LOG_BYTES = 1_000_000
LOG_BACKUPS = 3

log = logging.getLogger("edubotics_armlink")


class ArgumentError(Exception):
    pass


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ArgumentError(message)


def parse_args(argv):
    parser = _Parser(prog="edubotics_armlink", add_help=False)
    parser.add_argument("--ipc-handle", type=int, required=True)
    parser.add_argument("--follower", default="auto")
    parser.add_argument("--leader", default="auto")
    parser.add_argument("--log-dir", default=None)
    parser.add_argument("--bench", action="store_true")
    parser.add_argument("--relay-tick", default=None, choices=("timer", "state"))
    return parser.parse_args(argv)


def _configure_logging(log_dir) -> None:
    root = logging.getLogger("edubotics_armlink")
    root.setLevel(logging.INFO)
    if log_dir:
        os.makedirs(log_dir, exist_ok=True)
        handler = logging.handlers.RotatingFileHandler(os.path.join(log_dir, "armlink.log"), maxBytes=LOG_BYTES,
                                                       backupCount=LOG_BACKUPS, encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(threadName)s: %(message)s"))
        root.addHandler(handler)


def _explicit_ports(device):
    """A port lister that names exactly ``device`` (an explicit ``--follower``/``--leader``)."""
    from .discovery import ARMLINK_USB_IDS  # noqa: PLC0415

    class _Port:
        def __init__(self, name):
            self.device = name
            self.vid, self.pid = ARMLINK_USB_IDS[0]

    return lambda: [_Port(device)]


def main(argv=None, *, discover=None, clock=None) -> int:
    """The process; ``discover(core)`` (tests, the devboard's real-process harness) returns ``(follower, leader,
    follower_code)`` instead of discovering real ports."""
    sys.setswitchinterval(SWITCH_INTERVAL_S)                # before any thread exists (C3)
    try:
        args = parse_args(sys.argv[1:] if argv is None else argv)
    except ArgumentError as exc:
        log.error("bad arguments: %s", exc)
        return 2
    _configure_logging(args.log_dir)

    from . import clock as _clock  # noqa: PLC0415
    from . import discovery, ipc, link, teleop  # noqa: PLC0415

    clock = clock or _clock.SYSTEM
    teleop.opt_out_of_power_throttling()
    teleop.fine_clock()
    try:
        conn = ipc.connection_from_handle(args.ipc_handle)
    except ipc.HandleError as exc:
        log.error("%s", exc)
        return 3

    refused_device = None
    core = None

    def refused(result):
        return next((v.device for v in result.ports if v.kind == "board_refused"), None)

    def open_for_update():
        """The board discovery refused, on its port; looked for once more when it has another name by now."""
        found = None
        if refused_device is not None:
            found = discovery.open_for_update(refused_device, clock=clock, client_factory=core.board_client_factory)
        if found is None:
            leader = core.leader                    # of now: it may have come, or changed its socket, since the start
            again = discovery.discover(ports=None if args.follower == "auto" else _explicit_ports(args.follower), clock=clock,
                                       bench=args.bench, client_factory=core.board_client_factory,
                                       skip=() if leader is None else (leader.device,))
            for link_ in (again.follower, again.leader):
                if link_ is not None:
                    discovery.let_go(link_.client if link_ is again.follower else link_.bus)
            device = refused(again)
            if device is not None:
                found = discovery.open_for_update(device, clock=clock, client_factory=core.board_client_factory)
        return found

    def rediscover():
        """The board of an arm that was unplugged. One whose servos are silent is taken all the same (its USB plug came before
        its 12 V): its session tells the app so, and it finds its servos by itself. Dropped, it would keep its port, and
        opened again and again it would never come to rest."""
        if args.follower != "auto":
            result = discovery.discover(ports=_explicit_ports(args.follower), clock=clock, bench=args.bench,
                                        client_factory=core.board_client_factory)
        else:
            leader = core.leader
            result = discovery.discover(clock=clock, bench=args.bench, client_factory=core.board_client_factory,
                                        skip=() if leader is None else (leader.device,))
        if result.leader is not None:
            discovery.let_go(result.leader.bus)         # the scan's to find
        return result.follower

    core = link.ArmLink(conn, clock=clock, relay_tick=args.relay_tick, rediscover=rediscover,
                        open_for_update=open_for_update)
    if discover is not None:
        follower, leader, follower_code = discover(core)
    else:
        ports = None if args.follower == "auto" else _explicit_ports(args.follower)
        result = discovery.discover(ports=ports, clock=clock, bench=args.bench,
                                    client_factory=core.board_client_factory)
        follower, leader, follower_code, missing = result.follower, result.leader, result.follower_code, result.leader_missing
        refused_device = refused(result)
        if args.leader not in ("auto", "none") and leader is None:
            found = discovery.discover(ports=_explicit_ports(args.leader), clock=clock, bench=args.bench,
                                       client_factory=core.board_client_factory)
            leader, missing = found.leader, found.leader_missing
        scan = discovery.LeaderScan(owned=lambda: {core.follower_device}, clock=clock, leader=leader, missing=missing,
                                    ports=None if args.leader in ("auto", "none") else _explicit_ports(args.leader),
                                    on_event=lambda code: log.info("leader %s", code))
        core.set_leader_scan(scan)
    if follower is not None and follower_code != "ok":
        discovery.let_go(follower.client)               # the app hears why there is no arm, and starts nothing
    core.attach_follower(None if follower is None else follower.device,
                         None if follower is None or follower_code != "ok" else follower.client,
                         follower_code)
    core.attach_leader(leader)
    return run(core, clock)


def run(core, clock) -> int:
    """The threads and the timers until ``poll`` names an exit code."""
    stop = threading.Event()
    from . import teleop  # noqa: PLC0415

    def ipc_reader():
        try:
            while not stop.is_set():
                core.reader.read_once(0.1)
        except EOFError:
            core.end_of_engine()
        except Exception as exc:  # noqa: BLE001 - a broken stream ends the process
            log.error("the IPC reader stopped: %s: %s", type(exc).__name__, exc)
            core.fail(4)

    def request_worker():
        while not stop.is_set():
            request = core.next_request(0.1)
            if request is not None:
                core.answer(*request)

    def sender():
        while not stop.is_set():
            body = core.outbound.take(0.1)
            if body is None:
                continue
            try:
                core.send_body(body)
            except Exception as exc:  # noqa: BLE001
                log.warning("the engine's end does not take frames (%s)", type(exc).__name__)
                core.end_of_engine()
                return
            finally:
                core.outbound.sent()

    def relay():
        token = teleop.mmcss_enter()
        try:
            while not stop.is_set():
                core.tick.wait(clock, stop)
                now = clock.monotonic_ns()
                if core.tick.due(now):
                    try:
                        core.relay_tick(now)
                    except Exception:  # noqa: BLE001 - the relay never dies of one read
                        log.exception("relay tick failed")
        finally:
            teleop.mmcss_leave(token)

    def again_and_again(duty):
        while not stop.is_set():
            try:
                duty(clock.monotonic_ns())
            except Exception:  # noqa: BLE001
                log.exception("%s failed", duty.__name__)
            stop.wait(SUPERVISE_S)

    core.reader_threads = True
    client = core.client
    if client is not None:
        client.start()
    threads = [threading.Thread(target=t, args=a, name=n, daemon=True) for t, a, n in (
        (ipc_reader, (), "armlink-ipc-reader"), (request_worker, (), "armlink-requests"), (sender, (), "armlink-sender"),
        (relay, (), "armlink-relay"), (again_and_again, (core.supervise,), "armlink-supervisor"),
        (again_and_again, (core.look_after_the_leader,), "armlink-look"))]
    for thread in threads:
        thread.start()
    code = None
    while code is None:
        code = core.poll(clock.monotonic_ns())
        if code is None:
            clock.sleep(POLL_S)
    stop.set()
    log.info("the arm link ends with exit code %d", code)
    try:
        core.close()
    except Exception:  # noqa: BLE001 - closing never changes the exit code
        log.exception("closing failed")
    return code


def entry() -> None:
    code = main()
    logging.shutdown()
    os._exit(code)


if __name__ == "__main__":
    entry()
