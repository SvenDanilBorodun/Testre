# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""``pythonw -X utf8 -I -m edubotics_host [--web <dir>] [--parts <dir>]``: the app (spec C, C4-12). C7-01's launcher starts it.

A second start brings the first one's window to the front and ends. Exit 0: the app is over, or somebody else has it, and what there
was to say was said. Exit 3: there is no window on this PC, which a box has said. **Any other end is one nobody spoke of** (an error of
ours, a crash inside the browser's interface, „Task beenden“): whoever started the app says so and offers to open it again; the
station outlives it, saves what is being recorded and lets go, and the next start waits for that.

Its log is ``host.log`` beside the station's, by the same rules (``protokoll.py``); where a crash happened stands in it at the next
start (``faulthandler``).
"""

from __future__ import annotations

import argparse
import faulthandler
import os
from pathlib import Path
import sys
import threading
import traceback

from edubotics_proc import crash_report, log_drain, spawn

EXIT_NO_WINDOW = 3
HOME = Path(sys.executable).parents[1]


class _Log:
    """A stream into ``<folder>/host.log``, which nobody knows before the school's policy is read: until then it waits, on the
    thread ``log_drain.Aside`` writes from."""

    def __init__(self, console) -> None:
        self._console, self._stream = console, console
        self._known = threading.Event()

    def goes_to(self, logs: Path):
        """The ``Protokoll`` it is part of."""
        from edubotics_station import protokoll

        lines = protokoll.Protokoll(logs)
        self._stream = lines.tee(self._console, "host")
        self._known.set()
        return lines

    def nowhere(self) -> None:
        self._known.set()

    def write(self, text: str) -> None:
        self._known.wait()
        if self._stream is not None:
            self._stream.write(text)

    def flush(self) -> None:
        if self._stream is not None:
            self._stream.flush()


def _last_crash(logs: Path, lines) -> None:
    """What ``faulthandler`` wrote in the last host goes into the log, and the file is ready for this one. On Windows it writes down what
    ``ctypes`` then turned into an ordinary error as well: whether that window died is ``HostLock``'s to say."""
    try:
        logs.mkdir(parents=True, exist_ok=True)
        file = open(logs / "host-crash.txt", "a+", encoding="utf-8", errors="replace")   # noqa: SIM115 - as long as the process
        file.seek(0)
        for line in file.read(100_000).splitlines():
            lines.add(f"the last window's crash report: {line}", "host")
        file.truncate(0)
        faulthandler.enable(file, all_threads=False)
    except OSError as error:
        lines.add(f"no crash of this window can be written down ({type(error).__name__})", "host")


def _where(said: _Log):
    """The account's lock, the folder of the station's mark, and who knows of the arm; it reads the policy, as the station does."""
    from edubotics_host.single_instance import HostLock
    from edubotics_station import kit_state, policy, ports

    try:
        account = policy.Account(ports.user_sid(), ports.account_name())
        decided = policy.read(Path(__file__).resolve(), os.environ, account)
        root, kit = decided.user_root, kit_state.KitState(decided.kit_root, decided.for_machine, account)
        lines = said.goes_to(root / "logs")
    except BaseException:
        said.nowhere()
        raise
    return HostLock(root / "run" / "host.lock", lambda: _last_crash(root / "logs", lines)), root / "run", lambda: _what_is_said_of_the_arm(kit)


def _what_is_said_of_the_arm(kit):
    """``KitState``'s word for ``Machine.arm_left``; only read. Its 0.0 is „no arm is left“ and „somebody has the robot, which is theirs to
    say“ alike: so whether somebody has it is asked behind it, and once more what is left where they let go of it just then. Where there is
    no file yet, nobody has ever had the robot."""
    from edubotics_host.machine import HELD

    try:
        (kit.root / "owner.lock").stat()
    except FileNotFoundError:
        return 0.0
    left_s = kit.arm_left_s()
    if left_s != 0.0:
        return left_s
    return kit.arm_left_s() if kit.holder() is None else HELD


def _version() -> str:
    """The station's own (``edubotics_station.__main__``): both are files of one folder of the app."""
    from edubotics_station.__main__ import _version as version

    return version()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="edubotics_host", description="EduBotics.")
    parser.add_argument("--web", type=Path, default=HOME / "web", help="the student build")
    parser.add_argument("--parts", type=Path, default=HOME / "host", help="what stage_host.py staged")
    args = parser.parse_args(argv)
    crash_report.keep_memory_out()
    for name in [name for name in os.environ if name.upper().startswith("WEBVIEW2_")]:
        del os.environ[name]                     # another program's wishes for its own window: its folder, its switches
    from edubotics_host import app_window as window
    from edubotics_host import host, single_instance, smart_app_control, texts_de

    if smart_app_control.forbids(HOME):
        window.box_without_a_window(texts_de.SAC_BLOCKS_PILOT_DE)
        return 0
    mutex = single_instance.Mutex()
    other = single_instance.show_the_other() if mutex.taken else 0
    if other == single_instance.SHOWN:
        return 0
    console = _Log(sys.stderr)
    said = sys.stderr = log_drain.Aside(console)

    def log(line: str) -> None:
        print(line, file=said)
    found = None                                 # the account's lock and folder, where they had to be asked for already
    if mutex.taken and not other:
        try:
            found = _where(console)
            other = single_instance.who_has_the_name(found[0], host.ELSEWHERE_S)
        except Exception as error:   # noqa: BLE001 - the start goes on, and the station has the sentence for it
            log(f"nobody could be asked who has the name ({type(error).__name__})")
    if other == single_instance.HANGS:
        log("a host of this Windows session runs and does not answer: this one ends")
        window.box_without_a_window(texts_de.RUNS_HERE_DE)
    if other in (single_instance.SHOWN, single_instance.HANGS):
        return 0
    try:
        from edubotics_station.policy import STATION

        try:
            spawn.this_process_goes(spawn.STUDENT_SEES)
        except OSError as error:                 # a full PC is then slower to hear a click
            log(f"the window keeps its priority ({error})")
        shown = window.Window(Path(os.environ["LOCALAPPDATA"]) / STATION / "webview", args.parts, log)
        shown.open()
    except Exception as error:   # noqa: BLE001 - whatever it is, there is no window to say it in
        log(f"no window: {type(error).__name__}: {error}")
        console.nowhere()
        window.box_without_a_window(texts_de.NO_WINDOW_DE)
        return EXIT_NO_WINDOW

    def argv_of(control: int) -> list:
        return spawn.python_argv("-m", "edubotics_station", "--control", str(control), "--web", str(args.web))
    ours = shown.listener = host.Host(shown, _version(), args.web, argv_of, log)
    shown.soon(lambda: ours.start(lambda: found or _where(console), other == single_instance.CLOSING))
    shown.run()
    ours.over()
    return 0


def entry(argv=None) -> None:
    """``main``, and the end of the process, which waits for the last lines and for nothing else."""
    code = 1
    try:
        code = main(argv)
    except SystemExit as ended:                  # argparse's
        code = ended.code if isinstance(ended.code, int) else 1
    except BaseException:   # noqa: BLE001 - written down; whoever started the app says it
        traceback.print_exc()
    log_drain.drain(getattr(sys.stderr, "pending", lambda: 0), log_drain.WITHIN_S)
    log_drain.end_now(code)


if __name__ == "__main__":
    entry()
