# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A test rig around the soft board (spec B, B08): a host session, a heartbeat that runs by itself on
the injected clock, commands with their ACKs, the servo writes the simulated bus saw, and the trace
replay every scenario ends with. Dev/CI only, never shipped.

``Rig.run_us`` advances the board's own clock; with ``heartbeat(period_us)`` set, a HEARTBEAT reaches
the board at every period on the way (none when ``None``). ``do`` sends a command and runs the board
until its ACK (or ``max_cycles``) and returns the ACK's result name. ``goal_writes`` lists the goal
blocks (``SYNC_WRITE`` at register 41) per servo id since a mark in the bus's write log.
"""

from __future__ import annotations

import os
import sys
import tempfile

from . import feetech_sim as fs
from . import softboard as S

_HOST = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "firmware", "host")
if _HOST not in sys.path:
    sys.path.insert(0, _HOST)

import hostbuild  # noqa: E402

NAME_OF_CODE = {value: name for name, value in S.CODES.items()}
NAME_OF_CODE[0] = "ok"
HOME = (2048, 2465, 2465, 2048, 2048, 2635)
TICK = S.TICK_US
GOAL_BLOCK_ADDR = 41      # Acceleration, Goal_Position, Goal_Time, Goal_Speed: the kernel's goal block


def decode_sm(raw: int, sign_bit: int = 15) -> int:
    return fs.from_sign_magnitude(raw, sign_bit)


class Rig:
    """One soft board, its host and a heartbeat that runs by itself."""

    def __init__(self, bus=None, *, trace=True, **kw):
        self.sb = S.SoftBoard(bus, trace=trace, **kw)
        self.bus = self.sb.bus
        self.h = self.sb.host()
        self.period = None
        self.next_hb = None

    # ── time ───────────────────────────────────────────────────────────────
    @property
    def now(self) -> int:
        return self.sb.now_us

    def heartbeat(self, period_us):
        """HEARTBEATs every ``period_us`` from now on (the first one now); ``None`` stops them."""
        self.period = period_us
        if period_us is None:
            self.next_hb = None
        else:
            self.h.heartbeat()
            self.next_hb = self.now + period_us

    def run_until(self, board_us: int, on_tick=None):
        """Run the board to ``board_us`` with the heartbeats on the way; ``on_tick`` every 10 ms."""
        while True:
            nxt = board_us if self.next_hb is None else min(board_us, self.next_hb)
            if on_tick is None:
                self.sb.advance_to(nxt)
            else:
                while self.now < nxt:
                    self.sb.advance_to(min(nxt, self.now + TICK))
                    on_tick()
            if self.next_hb is not None and self.next_hb <= nxt:
                self.h.heartbeat()
                self.next_hb += self.period
            if nxt >= board_us:
                return

    def run_us(self, dt_us: int, on_tick=None):
        self.run_until(self.now + int(dt_us), on_tick)

    def cycles(self, n: int):
        """Run until n more bus ticks have run (heartbeats on the way)."""
        for _ in range(n):
            self.run_until(self.sb._next_tick)

    # ── commands ───────────────────────────────────────────────────────────
    def session(self, nonce=None, period_us=50_000):
        ack = self.h.hello(nonce=nonce)
        self.heartbeat(period_us)
        return ack

    def send(self, name, **fields):
        return self.h.send(name, fields)

    def ack(self, cid, since=0):
        """The ACK of ``cid`` among the frames received since index ``since`` (None: none yet)."""
        found = [f for _t, n, f, _s in self.sb.received()[since:] if n == "ACK" and f["cmd_id"] == cid]
        return found[-1] if found else None

    def do(self, name, max_cycles=3, **fields):
        """Send a command now and run until it is ACKed: its result's name ("ok", "latched", …)."""
        since = len(self.sb.received())
        cid = self.send(name, **fields)
        for _ in range(max_cycles):
            if self.ack(cid, since) is not None:
                break
            self.cycles(1)
        ack = self.ack(cid, since)
        self.last_ack = ack
        return None if ack is None else NAME_OF_CODE.get(ack["result"], ack["result"])

    def traj(self, points, flags=0, start_at_us=0, **kw):
        """TRAJ of [(t_us, ticks)]."""
        return self.do("TRAJ", flags=flags, purpose=0, start_at_us=start_at_us,
                       points=[{"t_us": t, "tick": list(p)} for t, p in points], **kw)

    def setpoint(self, q, v=(0,) * 6, span_us=0, seq=0):
        self.h.send("SETPOINT", {"seq": seq, "tick": list(q), "v_ff": list(v), "span_us": span_us})

    # ── what the board says and the bus saw ────────────────────────────────
    def view(self):
        return self.sb.view()

    @property
    def state(self) -> str:
        return self.sb.view()["state_name"]

    @property
    def latch(self) -> int:
        return self.sb.view()["latch"]

    def states(self):
        return self.h.states()

    def last_state(self):
        return self.h.last("STATE")

    def events(self, code=None):
        return self.h.events(code)

    def mark(self) -> int:
        return len(self.bus.write_log)

    def writes(self, since=0, addr=None):
        return [w for w in self.bus.write_log[since:] if addr is None or w.addr == addr]

    def goal_writes(self, since=0):
        """[(t_us, sid, goal tick)] of every goal block (SYNC_WRITE at 41) since the mark."""
        out = []
        for w in self.bus.write_log[since:]:
            if w.addr == GOAL_BLOCK_ADDR and len(w.data) >= 3:
                out.append((w.t_us, w.sid, decode_sm(w.data[1] | (w.data[2] << 8))))
        return out

    def torque_writes(self, since=0):
        return [(w.t_us, w.sid, w.data[40 - w.addr]) for w in self.bus.write_log[since:]
                if w.addr <= 40 < w.addr + len(w.data)]

    # ── the trace ──────────────────────────────────────────────────────────
    def replay(self, variant=None, tracker=None):
        """Replay this rig's trace in the sanitised runner: (returncode, stdout, stderr)."""
        variant = self.sb.variant if variant is None else variant
        tracker = self.sb.tracker if tracker is None else tracker
        binary = hostbuild.build_replay(variant, tracker, tuple(f"-D{d}" for d in self.sb.defines))
        fd, path = tempfile.mkstemp(suffix=".bptrace")
        os.close(fd)
        try:
            self.sb.save_trace(path)
            result = hostbuild.run(binary, path)
        finally:
            os.unlink(path)
        return result.returncode, result.stdout, result.stderr

    def close(self):
        self.sb.close()
