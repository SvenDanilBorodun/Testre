"""Probe (M19): can ArmLinkClient.heartbeat() be non-blocking over multiprocessing.connection?

(1) Shows that Connection.send_bytes BLOCKS once the peer stops reading (pipe full).
(2) Implements the contract settled in main spec §8.9 in miniature — a latest-wins single-slot
    mailbox drained by the client's one writer thread — and measures heartbeat() call time while the
    writer is blocked, then after the peer process is killed.
POSIX only (AF_UNIX); the Windows AF_PIPE leg is spike S11's.
"""
import multiprocessing as mp
import os
import signal
import struct
import tempfile
import threading
import time
from multiprocessing.connection import Client, Listener

AUTH = os.urandom(32)


def peer(address, mode, auth):
    conn = Client(address, authkey=auth)
    if mode == 'never_read':
        time.sleep(3600)
    while True:
        conn.recv_bytes()


class MiniClient:
    """The heartbeat path of the settled contract, nothing else."""

    def __init__(self, conn):
        self._conn = conn
        self._lock = threading.Lock()          # held only around slot reads/writes, never across I/O
        self._hb_slot = None
        self._wake = threading.Event()
        self.link_up = True
        self.coalesced = 0
        self.sent = 0
        threading.Thread(target=self._writer, daemon=True).start()

    def heartbeat(self, sensor_age_s):
        try:
            if not self.link_up:
                return False
            frame = struct.pack('<BIH', 0x82, 0, min(int(sensor_age_s * 1000), 65535))
            with self._lock:
                if self._hb_slot is not None:
                    self.coalesced += 1
                self._hb_slot = frame
            self._wake.set()
            return True
        except Exception:  # never raises into the engine's timer callback
            return False

    def _writer(self):
        while self.link_up:
            self._wake.wait()
            self._wake.clear()
            with self._lock:
                frame, self._hb_slot = self._hb_slot, None
            if frame is None:
                continue
            try:
                self._conn.send_bytes(frame)
                self.sent += 1
            except (OSError, EOFError, BrokenPipeError):
                self.link_up = False


def main():
    d = tempfile.mkdtemp()
    os.chmod(d, 0o700)

    # (1) raw send_bytes against a peer that never reads
    addr = os.path.join(d, 'p1')
    lst = Listener(addr, authkey=AUTH)
    p = mp.Process(target=peer, args=(addr, 'never_read', AUTH), daemon=True)
    p.start()
    conn = lst.accept()
    sent, blocked = [0], threading.Event()

    def flood():
        frame = b'\x82' + b'\0' * 9
        while True:
            conn.send_bytes(frame)
            sent[0] += 1

    t = threading.Thread(target=flood, daemon=True)
    t.start()
    last = -1
    for _ in range(30):
        time.sleep(0.1)
        if sent[0] == last:
            blocked.set()
            break
        last = sent[0]
    print(f'(1) raw send_bytes, peer never reads: stopped returning after {sent[0]} frames '
          f'({sent[0] * 14} B incl. 4-byte length) -> blocks={blocked.is_set()}')

    # (2) the mailbox client on the same full pipe
    c = MiniClient(conn)   # writer will block forever on this full pipe
    times = []
    for _ in range(2000):
        t0 = time.perf_counter_ns()
        ok = c.heartbeat(0.01)
        times.append(time.perf_counter_ns() - t0)
        assert ok
    times.sort()
    print(f'(2) heartbeat() while the writer is blocked: 2000 calls, p50 {times[1000]/1000:.1f} us, '
          f'p99 {times[1980]/1000:.1f} us, max {times[-1]/1000:.1f} us; coalesced {c.coalesced}')

    # (3) peer process killed: the next writer attempt fails, heartbeat() returns False at once
    addr2 = os.path.join(d, 'p2')
    lst2 = Listener(addr2, authkey=AUTH)
    p2 = mp.Process(target=peer, args=(addr2, 'read', AUTH), daemon=True)
    p2.start()
    conn2 = lst2.accept()
    c2 = MiniClient(conn2)
    for _ in range(20):
        c2.heartbeat(0.01)
        time.sleep(0.05)
    os.kill(p2.pid, signal.SIGKILL)
    p2.join()
    t_kill = time.monotonic()
    falses, first_false = 0, None
    call_max = 0
    for _ in range(200):
        t0 = time.perf_counter_ns()
        r = c2.heartbeat(0.01)
        call_max = max(call_max, time.perf_counter_ns() - t0)
        if not r:
            falses += 1
            if first_false is None:
                first_false = time.monotonic() - t_kill
        time.sleep(0.005)
    print(f'(3) peer killed: sent before kill {c2.sent}; heartbeat() returned False after '
          f'{(first_false or float("nan"))*1000:.1f} ms; {falses}/200 calls False; '
          f'max call time {call_max/1000:.1f} us; no exception reached the caller')
    p.kill()


if __name__ == '__main__':
    main()
