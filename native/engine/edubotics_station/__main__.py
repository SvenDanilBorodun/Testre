# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""``python -X utf8 -I -m edubotics_station --control <n> --web <dir>``: the station (spec C, C4-07; Appendix 4 B1).

The host starts it with one end of a control channel, the one-time key of its window as the first stdin line and the
directory of the student build. It binds the account's port and says ``port {port}``, then ``ready``; the host opens
exactly that port. A stored port that is taken is ``bind_failed {port}`` and nothing else: the station waits for
``rebind {new_port}``, tries the same port again, or with ``new_port`` moves to the next free one and says so in German.
``shutdown`` and the channel's end stop it, exit 0. It refuses to start in one English line: exit 2 without a key, the
account's ``LOCALAPPDATA`` or a build it can serve, exit 3 when ``--control`` names no channel. Exit 4 is the user's:
the account's settings cannot be read, and the last line of stderr is the German sentence the host shows. Exit 5: its
listener ended, so nobody can reach it any more; the host starts the next one.

``main`` imports the front itself, because aiohttp makes its TLS contexts when it is imported: Windows' certificate
store (``net_trust``) goes in front of that import. The school's proxy is looked up beside the start, never in its way.
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import json
import os
from pathlib import Path
import sys
import threading

from edubotics_proc import listening_loop, log_drain, net_trust
from edubotics_proc.channel import Channel, ChannelError
from edubotics_proc.internal_zone import read_secret
from edubotics_runtime.logger import SINK, Logger

EXIT_REFUSED = 2
EXIT_BAD_CONTROL = 3
EXIT_UNREADABLE_SETTINGS = 4
EXIT_NOT_REACHABLE = 5
_LISTENER_ENDED = {"event": "the listener ended"}      # ours, never the host's: compared by identity
_LOGGER = Logger("edubotics_station")


def _refuse(code: int, text: str) -> int:
    print(f"edubotics_station: refusing to start: {text}", file=sys.stderr, flush=True)
    return code


def _say(control: Channel, event: str, **fields) -> None:
    try:
        control.send(event, **fields)
    except OSError:
        _LOGGER.warning(f"control channel: {event!r} was not sent, the host is gone")   # its end stops the station


def _read(control: Channel, loop, events: asyncio.Queue) -> None:
    """The channel's one reader: every event into ``events``, then ``None`` at its end."""
    with contextlib.suppress(RuntimeError):                  # the loop is closed: the station is ending
        try:
            for line in control.lines():
                try:
                    event = json.loads(line)
                    is_one = isinstance(event["event"], str)
                except (ValueError, TypeError, KeyError):
                    is_one = False
                if is_one:
                    loop.call_soon_threadsafe(events.put_nowait, event)
                else:                                        # never quoted: an event of the host may carry a key
                    _LOGGER.error("control channel: a line that is no event was skipped")
        finally:
            loop.call_soon_threadsafe(events.put_nowait, None)


async def _run(control: Channel, front, account: str, settings_file: Path) -> int:
    """Serve until the host's stop, or until the listener ended; the exit code."""
    from edubotics_station import ports

    events: asyncio.Queue = asyncio.Queue()
    threading.Thread(target=_read, args=(control, asyncio.get_running_loop(), events), daemon=True,
                     name="station-control").start()
    serving = False
    event = {"event": "rebind", "new_port": False}          # the start is the first try
    while event is not None and event is not _LISTENER_ENDED and event["event"] != "shutdown":
        if event["event"] == "rebind" and not serving:
            new_port = event.get("new_port") is True
            try:
                listener = await asyncio.to_thread(ports.open_listener, account, settings_file, new_port)
            except ports.PortTaken as taken:
                _say(control, "bind_failed", port=taken.port)
            else:
                port = listener.getsockname()[1]
                await front.serve(listener)
                serving = True
                watching = asyncio.create_task(listening_loop.ended(listener))
                watching.add_done_callback(lambda task: events.put_nowait(_LISTENER_ENDED))
                _say(control, "port", port=port)
                _say(control, "ready")
        else:
            _LOGGER.warning(f"control channel: the event {event['event']!r} changes nothing now")
        event = await events.get()
    if event is _LISTENER_ENDED:
        _LOGGER.error("the listener ended, nobody can reach the station any more: it stops")
    if serving:
        await front.stop()
    return EXIT_NOT_REACHABLE if event is _LISTENER_ENDED else 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="edubotics_station", description="The EduBotics station.")
    parser.add_argument("--control", type=int, required=True, help="the inherited end of the control channel")
    parser.add_argument("--web", type=Path, required=True, help="the student build, with its web-manifest.json")
    args = parser.parse_args(argv)
    if not os.environ.get("LOCALAPPDATA"):
        return _refuse(EXIT_REFUSED, "LOCALAPPDATA names no folder for this account's settings")
    try:
        control = Channel.from_handle(args.control)
    except ChannelError as error:
        return _refuse(EXIT_BAD_CONTROL, f"--control {args.control}: {error}")
    try:
        key = read_secret(sys.stdin.buffer)
    except (AttributeError, ValueError):                     # AttributeError: no stdin at all
        return _refuse(EXIT_REFUSED, "the first line of stdin is not the one-time key")
    net_trust.trust_the_system_store()
    from edubotics_station import logging_redact, ports, school_proxy, settings, static
    from edubotics_station.front import Front

    logging_redact.install()
    school_proxy.SchoolProxy().look_up()
    try:
        front = Front(args.web, key)
    except static.BadManifest as error:
        return _refuse(EXIT_REFUSED, str(error))
    settings_file = Path(os.environ["LOCALAPPDATA"], "EduBoticsStation", "settings.json")
    unreadable = None
    try:
        code = asyncio.run(_run(control, front, ports.user_sid(), settings_file),
                           loop_factory=listening_loop.new_event_loop)
    except settings.Unreadable as error:
        unreadable = error
    finally:
        log_drain.drain(SINK.pending)
    if unreadable is None:
        return code
    print(unreadable, file=sys.stderr, flush=True)
    return EXIT_UNREADABLE_SETTINGS


if __name__ == "__main__":
    sys.exit(main())
