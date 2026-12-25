# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""``python -X utf8 -I -m edubotics_station --control <n> --web <dir>``: the station (spec C, C4-07, C4-08a; Appendix 4 B1).

The host starts it with one end of a control channel, the one-time key of its window as the first stdin line and the
directory of the student build. It binds the account's port and says ``port {port}``, then ``ready``; the host opens
exactly that port. A stored port that is taken is ``bind_failed {port}`` and nothing else: the station waits for
``rebind {new_port}``, tries the same port again, or with ``new_port`` moves to the next free one and says so in German.
``new_session {key}`` (the window's browser process died, C4-12) is answered by ``session_ready`` once ``key``, and only it,
opens the next session.
``close`` is the page's wish (``POST /host/close``): the environment has ended, and the host answers with ``shutdown``.
``shutdown`` and the channel's end stop it, exit 0. It refuses to start in one English line: exit 2 without a key, the
account's ``LOCALAPPDATA`` or a build it can serve, exit 3 when ``--control`` names no channel. Exit 4 is the user's:
the account's settings cannot be read, or the school's policy names a folder no data may lie in, and the last line of
stderr is the German sentence the host shows. Exit 5: its listener ended, so nobody can reach it any more; the host starts
the next one.

Every way out ends the children first, in their order (``supervisor``), while the page is still served. ``shutdown`` with
the reason ``session_end`` is a logoff: Windows gives it a few seconds. However a stop hangs, the process is gone
``STATION_PARENT_GONE_BUDGET_S`` after it was asked for, and Windows ends what it still held with it (exit 6).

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
import time
import traceback

from edubotics_proc import crash_report, identity, listening_loop, log_drain, net_trust
from edubotics_proc.awake_clock import SLICE_S, AwakeClock
from edubotics_proc.channel import Channel, ChannelError
from edubotics_proc.internal_zone import read_secret
from edubotics_runtime.logger import SINK, Logger

EXIT_REFUSED = 2
EXIT_BAD_CONTROL = 3
EXIT_UNREADABLE_SETTINGS = 4
EXIT_NOT_REACHABLE = 5
EXIT_OVERDUE = 6
LAST_WORDS_S = 1.0
LAST_LINES_S = 1.0       # at every end, for a disk and a reader that hang: a logoff's four seconds and this are within its six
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


def _read(control: Channel, loop, events: asyncio.Queue, last_resort: "_LastResort") -> None:
    """The channel's one reader: every event into ``events``, then ``None`` at its end. It arms the last resort itself: the
    loop may be what hangs."""
    with contextlib.suppress(RuntimeError):                  # the loop is closed: the station is ending
        try:
            for line in control.lines():
                try:
                    event = json.loads(line)
                    is_one = isinstance(event["event"], str)
                except (ValueError, TypeError, KeyError):
                    is_one = False
                if is_one:
                    if event["event"] == "shutdown":
                        last_resort.arm()
                    loop.call_soon_threadsafe(events.put_nowait, event)
                else:                                        # never quoted: an event of the host may carry a key
                    _LOGGER.error("control channel: a line that is no event was skipped")
        finally:
            last_resort.arm()
            loop.call_soon_threadsafe(events.put_nowait, None)


class _LastResort:
    """Ends this process, whatever hangs in it: whoever starts the next station finds the port and the arm free. It
    depends on nothing. Both its threads run before the first child does: Windows starts a new one under the lock of its
    loader, which may be what hangs. It ends the process without a word to anybody, and what it has to say is said beside it,
    while it waits ``LAST_WORDS_S`` and no longer: the reader of a line may be dead, and a disk may hang. A PC that sleeps
    in the middle of a stop uses none of the time up."""

    def __init__(self) -> None:
        self._armed, self._speaking = threading.Event(), threading.Event()
        for run in (self._end, self._speak):
            threading.Thread(target=run, daemon=True, name="station-last-resort").start()

    def arm(self) -> None:
        """The stop begins now."""
        self._armed.set()

    def _end(self) -> None:
        from edubotics_station.supervisor import STATION_PARENT_GONE_BUDGET_S

        self._armed.wait()
        try:
            clock = AwakeClock()
            end = clock.now() + STATION_PARENT_GONE_BUDGET_S
            while clock.now() < end:
                time.sleep(SLICE_S)
            self._speaking.set()
            time.sleep(LAST_WORDS_S)
        finally:
            log_drain.end_now(EXIT_OVERDUE)

    def _speak(self) -> None:
        self._speaking.wait()
        print("edubotics_station: not gone long after its stop: it ends as it is", file=sys.stderr, flush=True)


async def _run(control: Channel, front, account: str, settings_file: Path, supervised, last_resort) -> int:
    """Serve until the host's stop, or until the listener ended; the exit code. ``supervised``: the children's owner."""
    from edubotics_station import ports

    events: asyncio.Queue = asyncio.Queue()
    threading.Thread(target=_read, args=(control, asyncio.get_running_loop(), events, last_resort), daemon=True,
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
                supervised.start()
        elif event["event"] == "new_session" and serving:
            if front.new_session(event.get("key")):
                _say(control, "session_ready")
            else:
                _LOGGER.error("control channel: the key of a new session is none")
        else:
            _LOGGER.warning(f"control channel: the event {event['event']!r} changes nothing now")
        event = await events.get()
    if event is _LISTENER_ENDED:
        last_resort.arm()
        _LOGGER.error("the listener ended, nobody can reach the station any more: it stops")
    if serving:
        supervised.leave(session_end=event is not None and event.get("reason") == "session_end")
        ended = asyncio.wrap_future(supervised.done)
        while not ended.done():                             # a logoff may come in the middle of an orderly end
            following = asyncio.ensure_future(events.get())
            await asyncio.wait({ended, following}, return_when=asyncio.FIRST_COMPLETED)
            if following.done() and (later := following.result()) is not None and later.get("reason") == "session_end":
                supervised.leave(session_end=True)
            following.cancel()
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
    crash_report.keep_memory_out()
    net_trust.trust_the_system_store()
    from edubotics_station import (kit_state, logging_redact, policy, ports, protokoll, robot_env, school_proxy, settings,
                                   static, supervisor, system_api)
    from edubotics_station.front import Front

    logging_redact.install()
    school_proxy.SCHOOL_PROXY.look_up()
    account = policy.Account(ports.user_sid(), ports.account_name())
    try:
        front = Front(args.web, key)
        decided = policy.read(Path(__file__).resolve(), os.environ, account)
    except static.BadManifest as error:
        return _refuse(EXIT_REFUSED, str(error))
    except policy.Refused as refusal:
        if refusal.why:
            print(f"edubotics_station: {refusal.why}", file=sys.stderr, flush=True)
        return _say_german(refusal)
    root = decided.user_root
    lines = protokoll.Protokoll(root / "logs")
    sys.stderr = lines.tee(sys.stderr, "station")
    kit = kit_state.KitState(decided.kit_root, decided.for_machine, account)
    place = robot_env.Place(root, root / "settings.json", kit)
    supervised = supervisor.Supervisor(front.hops, place, lines, arm=kit.arm, **supervisor.children())
    front.system_api = system_api.SystemApi(supervised, kit, decided, lines, _version(), lambda: _say(control, "close"))
    last_resort = _LastResort()
    mark = identity.OwnMark(root / "run" / "station.lock")
    try:
        mark.write()
    except OSError as error:                                 # a full disk: a station that hangs is not found by the next host
        _LOGGER.error(f"station.lock could not be written ({type(error).__name__})")
    unreadable = None
    try:
        code = asyncio.run(_run(control, front, account.sid, root / "settings.json", supervised, last_resort),
                           loop_factory=listening_loop.new_event_loop)
    except settings.Unreadable as error:
        unreadable = error
    finally:
        kit.release()
        mark.remove()
    return code if unreadable is None else _say_german(unreadable)


def _say_german(sentence) -> int:
    log_drain.drain(SINK.pending)                            # it is the last line
    print(" ".join(str(sentence).split()), file=sys.stderr, flush=True)
    return EXIT_UNREADABLE_SETTINGS


def _version() -> str:
    """The app's version, ``VERSION`` of the repository or of the build."""
    import edubotics_sources

    try:
        return Path(edubotics_sources.abspath("VERSION")).read_text("ascii").strip()
    except (OSError, ValueError):
        return ""


def entry(argv=None) -> None:
    """``main``, and the end of the process: the interpreter's own end waits for whoever has to read the last line, and for
    every thread."""
    said = sys.stderr = log_drain.Aside(sys.stderr)
    code = 1
    try:
        code = main(argv)
    except SystemExit as ended:                              # argparse's
        code = ended.code if isinstance(ended.code, int) else 1
    except BaseException:   # noqa: BLE001 - said, and the process still ends
        traceback.print_exc()
    log_drain.drain(lambda: SINK.pending() + said.pending(), LAST_LINES_S)
    log_drain.end_now(code)


if __name__ == "__main__":
    entry()
