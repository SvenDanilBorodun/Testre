# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The arm link as a real child process on a real pipe, with the soft board in it (spec B, B14; dev/CI only, never
shipped).

    python -m edubotics_devboard.armlink_child --ipc-handle <fd> [--no-leader] [--report <path>]
                                               [--relay-tick timer|state] [--update-key <hex>] [--erase-ms <ms>] [--verify-ms <ms>]

The arm link's own ``__main__.main`` runs exactly as the station starts it; only discovery is replaced: the follower
is the soft board (the firmware core with the kernel) on the simulated V1 on the WALL clock behind a thread-safe
port (``WallPort``: every call into the core under one lock, the board's ticks run by whichever read polls, never a
sleep under the lock and never a write that waits for it), the leader a simulated bus on the wall clock. ``--report`` writes one JSON line when the arm
link is up — its switch interval, the open file descriptors (Windows: handles) before ``main`` and once discovery ran
(each with what it is: its ``/proc/self/fd`` target on Linux, else its kind), and whether any listener, bound socket,
FIFO or named pipe was created (``bind``/``listen``/``mkfifo``/``CreateNamedPipe`` are watched) — and a second one when it ends. What the harness itself holds
is taken before that baseline: its library build and libffi's closure set-up (``_set_up_libffi``). With ``--update-key`` (the raw public half, X‖Y, of a key the test
keeps) the board runs build 1 and takes updates signed with it; an erase takes ``--erase-ms``, the check of the image ``--verify-ms``. Used by the
``RealProcess`` classes of ``test_native_armlink_*.py``; their bounds are loose (FX-E3).
"""

from __future__ import annotations

import argparse
import collections
import ctypes
import json
import os
import socket
import stat
import sys
import tempfile
import threading
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
for _p in (os.path.abspath(os.path.join(_HERE, "..")), os.path.abspath(os.path.join(_HERE, "..", "..", "armlink")),
           os.path.abspath(os.path.join(_HERE, "..", "..", "protocol"))):
    if _p not in sys.path:
        sys.path.insert(0, _p)

POSE = [0.1, 0.95, 1.05, -0.4, 0.1, 0.6]
POLL_S = 0.0005


class PacedClock:
    """Simulated time paced by the wall clock: ``now_us`` moves only by ``advance``/``advance_to``, which wait until
    the wall clock is there. A ``RealClock`` reads the wall clock itself, so every tick the soft board runs a moment
    after its slot looks like an overrun to it and the slot is skipped (the board then ran at 50 Hz)."""

    def __init__(self):
        self._t0 = time.monotonic_ns()
        self.now_us = 0

    def wall_us(self) -> int:
        return (time.monotonic_ns() - self._t0) // 1000

    def monotonic(self) -> float:
        return self.now_us / 1e6

    def advance(self, dt_us: int) -> None:
        self.advance_to(self.now_us + max(0, int(dt_us)))

    def advance_to(self, t_us: int) -> None:
        if t_us <= self.now_us:
            return
        wait = t_us - self.wall_us()
        if wait > 0:
            time.sleep(wait / 1e6)
        self.now_us = int(t_us)


class WallPort:
    """The soft board's link, pyserial-shaped, for real threads on the wall clock (the board on a ``PacedClock``).

    **A write waits for nobody.** It lies on the wire with the moment it was written, and the board hears it at that moment of
    its own time, whenever this process gets round to running it. A cable has no lock; with one a writer waited up to 1.9 s on a
    busy PC for a read that made up the board's lost time, the board had no heartbeat meanwhile, and an ordinary lesson broke off."""

    def __init__(self, sb, timeout: float = 0.01, lock=None):
        self.sb = sb
        self.timeout = timeout
        self.lock = lock if lock is not None else threading.Lock()   # one lock per soft board, shared by its ports
        self.baudrate = 2_000_000
        self.dtr = self.rts = False
        self.is_open = True
        self.failed = False                                   # True: the cable is pulled, every call raises
        self._wire = collections.deque()                      # (when it was written, the bytes), not heard yet

    def _check(self) -> None:
        if self.failed:
            raise OSError("the device was removed")

    @property
    def in_waiting(self) -> int:
        self._check()
        with self.lock:
            return len(self.sb._unread)                       # noqa: SLF001 - the board's outgoing bytes

    def write(self, data) -> int:
        self._check()
        self._wire.append((self.sb.clock.wall_us(), bytes(data)))
        return len(data)

    def _run_due(self) -> None:
        """Every tick whose slot the wall clock has passed, and between them what was written then (lock held)."""
        sb = self.sb
        while True:
            epoch = sb.clock.now_us - sb.now_us               # another one behind each start of the board
            slot = sb._next_tick + epoch                      # noqa: SLF001
            if self._wire and self._wire[0][0] < slot:
                written, data = self._wire.popleft()
                sb.advance_to(max(sb.now_us, written - epoch))
                sb.link_rx(data)
            elif slot <= sb.clock.wall_us():
                sb.advance_to(sb._next_tick)                  # noqa: SLF001
            else:
                return

    def read(self, size: int = 1) -> bytes:
        deadline = time.monotonic() + (self.timeout or 0.0)
        while True:
            self._check()
            with self.lock:
                self._run_due()
                pending = self.sb._unread                     # noqa: SLF001
                if len(pending) >= max(1, size) or (pending and time.monotonic() >= deadline):
                    out = bytes(pending[:size])
                    del pending[:size]
                    return out
            if time.monotonic() >= deadline:
                return b""
            time.sleep(POLL_S)

    def reset_input_buffer(self) -> None:
        with self.lock:
            self.sb._unread.clear()                           # noqa: SLF001

    def close(self) -> None:
        self.is_open = False


class DeafPort(WallPort):
    """A ``WallPort`` whose board lives on a thread of its own, as a real one does: while it erases a sector it neither
    hears nor answers, and the host's reads and writes go on meanwhile."""

    def __init__(self, sb, timeout: float = 0.01):
        super().__init__(sb, timeout)
        self._wires = threading.Lock()
        self._to_host = bytearray()
        threading.Thread(target=self._board, name="soft-board", daemon=True).start()

    def _board(self) -> None:
        while self.is_open:
            with self.lock:
                self._run_due()
                said = bytes(self.sb._unread)                 # noqa: SLF001 - the board's outgoing bytes
                self.sb._unread.clear()                       # noqa: SLF001
            with self._wires:
                self._to_host += said
            time.sleep(POLL_S)

    @property
    def in_waiting(self) -> int:
        self._check()
        with self._wires:
            return len(self._to_host)

    def read(self, size: int = 1) -> bytes:
        deadline = time.monotonic() + (self.timeout or 0.0)
        while True:
            self._check()
            with self._wires:
                if len(self._to_host) >= max(1, size) or (self._to_host and time.monotonic() >= deadline):
                    out = bytes(self._to_host[:size])
                    del self._to_host[:size]
                    return out
            if time.monotonic() >= deadline:
                return b""
            time.sleep(POLL_S)

    def reset_input_buffer(self) -> None:
        with self._wires:
            self._to_host.clear()


def _file_handles() -> dict:
    """On Windows: every handle of this process that is a file, a device, a pipe or a socket, and which of them. Handles
    are small multiples of four; ``GetFileType`` answers nothing for one that is free or another kind of object."""
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.GetFileType.argtypes = [ctypes.c_void_p]
    out = {}
    for number in range(4, 1 << 16, 4):
        ctypes.set_last_error(0)
        kind = kernel32.GetFileType(number)
        if kind or ctypes.get_last_error() == 0:
            out[number] = {1: "file or directory", 2: "character device", 3: "pipe or socket"}.get(kind, "device")
    return out


def _fds() -> list:
    if sys.platform == "win32":
        return sorted(_file_handles())
    try:
        return sorted(int(n) for n in os.listdir("/dev/fd"))
    except OSError:
        return []


_KINDS = ((stat.S_ISSOCK, "socket"), (stat.S_ISFIFO, "pipe"), (stat.S_ISREG, "file"), (stat.S_ISDIR, "directory"),
          (stat.S_ISCHR, "character device"), (stat.S_ISBLK, "block device"))


def _fd_targets(fds) -> dict:
    """What each listed descriptor is: its ``/proc/self/fd`` target (Linux), else its kind; None for one no longer
    open (the listing's own). Neither ``readlink`` nor ``fstat`` opens a descriptor."""
    if sys.platform == "win32":
        kinds = _file_handles()
        return {str(n): kinds.get(n) for n in fds}
    out = {}
    for n in fds:
        try:
            out[str(n)] = os.readlink(f"/proc/self/fd/{n}")
            continue
        except OSError:
            pass
        try:
            mode = os.fstat(n).st_mode
        except OSError:
            out[str(n)] = None
            continue
        out[str(n)] = next((kind for test, kind in _KINDS if test(mode)), "other")
    return out


_LIBFFI = []


def _set_up_libffi() -> None:
    """One ctypes callback before the baseline, kept for the process's life. The soft board — this harness, never
    the arm link — hands the firmware core its HAL as ctypes callbacks, and libffi's first closure in a process
    opens the file its trampolines are mapped from and keeps it open: with static trampolines (libffi built without
    ``--disable-exec-static-tramp``, e.g. Ubuntu 26.04's 3.5.2) its own shared object, else, under SELinux or where
    a writable and executable mapping is refused, a temporary executable file. Taken in discovery, that descriptor
    was counted as one the arm link opened."""
    _LIBFFI.append(ctypes.CFUNCTYPE(None)(lambda: None))


_CREATED = []


def _watch_creations() -> None:
    """Record every bind, listen, mkfifo and CreateNamedPipe of this process (the arm link must create none)."""
    bind, listen = socket.socket.bind, socket.socket.listen

    def watched_bind(self, *a, **kw):
        _CREATED.append("bind")
        return bind(self, *a, **kw)

    def watched_listen(self, *a, **kw):
        _CREATED.append("listen")
        return listen(self, *a, **kw)

    socket.socket.bind = watched_bind
    socket.socket.listen = watched_listen
    if hasattr(os, "mkfifo"):
        mkfifo = os.mkfifo

        def watched_mkfifo(*a, **kw):
            _CREATED.append("mkfifo")
            return mkfifo(*a, **kw)

        os.mkfifo = watched_mkfifo
    if sys.platform == "win32":
        import _winapi  # noqa: PLC0415 - Windows only

        create = _winapi.CreateNamedPipe

        def watched_create(*a, **kw):
            _CREATED.append("CreateNamedPipe")
            return create(*a, **kw)

        _winapi.CreateNamedPipe = watched_create


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--ipc-handle", type=int, required=True)
    parser.add_argument("--no-leader", action="store_true")
    parser.add_argument("--report", default=None)
    parser.add_argument("--relay-tick", default=None)
    parser.add_argument("--update-key", type=bytes.fromhex, default=None)
    parser.add_argument("--erase-ms", type=int, default=0)
    parser.add_argument("--verify-ms", type=int, default=0)
    args = parser.parse_args(argv)
    from edubotics_devboard import softboard as S  # noqa: PLC0415

    S.load_library()                       # the harness's own build (a temp directory of hostbuild's) comes first
    _set_up_libffi()                       # and so does libffi's closure file (the soft board's callbacks)
    temp_before = sorted(os.listdir(tempfile.gettempdir()))
    fds_before = _fds()
    fd_targets_before = _fd_targets(fds_before)
    _watch_creations()

    from edubotics_armlink import __main__ as armlink_main  # noqa: PLC0415
    from edubotics_armlink import leader_bus as lb  # noqa: PLC0415
    from edubotics_armlink.discovery import LeaderLink  # noqa: PLC0415
    from edubotics_armlink.transport import Transport  # noqa: PLC0415
    from edubotics_boardproto import arm_spec_gen as spec  # noqa: PLC0415
    from edubotics_boardproto import convert  # noqa: PLC0415

    from edubotics_devboard import feetech_sim as fs  # noqa: PLC0415

    ticks = [convert.rad_to_tick(q, s) for q, s in zip(POSE, convert.JOINT_SIGNS)]
    keep = {}

    def report(**fields):
        if args.report:
            with open(args.report, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(fields) + "\n")

    def discover(core):
        flash = {}
        if args.update_key is not None:
            from edubotics_devboard import softflash  # noqa: PLC0415

            flash = {"flash": softflash.SoftFlash(softflash.make_image(1, update_key=args.update_key)),
                     "flash_erase_ms": args.erase_ms, "verify_ms": args.verify_ms}
        sb = S.SoftBoard(fs.v1_arm(present=ticks, clock=PacedClock()), **flash)
        keep["sb"] = sb
        port = WallPort(sb) if args.update_key is None else DeafPort(sb)
        client = core.board_client_factory(Transport(port))
        result = client.connect()
        if result.code != "ok":
            return None, None, result.code
        leader = None
        if not args.no_leader:
            leader_sim = fs.leader_arm(state="provisioned", present=ticks, clock=fs.RealClock())
            keep["leader"] = leader_sim
            leader = LeaderLink("leader-sim", lb.LeaderBus(Transport(leader_sim.serial(timeout=0.01))))
        from edubotics_armlink.discovery import FollowerLink  # noqa: PLC0415

        fds_up = _fds()
        report(stage="up", switch_interval=sys.getswitchinterval(), fds_before=fds_before, fds_up=fds_up,
               fd_targets_before=fd_targets_before, fd_targets_up=_fd_targets(fds_up), created=list(_CREATED),
               pid=os.getpid(), spec_hash=spec.ARM_SPEC_HASH.hex(), temp_before=temp_before)
        return FollowerLink("follower-sim", client, result.hello_ack), leader, "ok"

    argv_main = ["--ipc-handle", str(args.ipc_handle)]
    if args.relay_tick:
        argv_main += ["--relay-tick", args.relay_tick]
    code = armlink_main.main(argv_main, discover=discover)
    report(stage="end", code=code, fds_end=_fds(), created=list(_CREATED),
           temp_end=sorted(os.listdir(tempfile.gettempdir())))
    return code


if __name__ == "__main__":
    code = main()
    sys.stdout.flush()
    os._exit(code)
