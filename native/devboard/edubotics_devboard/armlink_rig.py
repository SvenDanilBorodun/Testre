# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The arm link's rail on the soft board (spec B, B13; dev/CI only, never shipped).

``RailRig`` places the simulated V1 at a pose (radians, follower joint order), boots the soft board on
it, connects the arm link's board client over the soft board's in-process port on the injected clock,
energises when asked, and wires the board's STATE stream into a ``Rail``. While it runs, a HEARTBEAT
goes out every 50 ms of simulated time, as the engine's 20 Hz heartbeat would arrive. ``aborts`` lists the
causes the rail reported through ``on_abort``; ``port.host_filter`` puts a test's hand on the host → board
direction of the link (a frame lost on the wire, or changed on its way).

``goal_at`` answers what the servos were last commanded at a board time: the goal blocks the board
wrote on the simulated bus (``SYNC_WRITE`` at register 41), the newest one at or before it per servo —
an idle HOLD writes nothing, so a servo then keeps the goal it was last given.

``DriverRail`` is the oracle: today's V1 driver's own ``_trajectory_cb`` installs a message and its own
``_write_targets`` writes what its write loop would at an offset from the install (``driver_harness``,
by AST); a message is ``[(positions, sec, nanosec)]`` as ``builtin_interfaces/Duration`` carries it.
"""

from __future__ import annotations

import math
import os
import sys
import types

from . import driver_harness as dh
from . import feetech_sim as fs
from . import softboard as S

_ARMLINK = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "armlink"))
if _ARMLINK not in sys.path:
    sys.path.insert(0, _ARMLINK)

from edubotics_armlink import board_client as bc  # noqa: E402
from edubotics_armlink import rail as R  # noqa: E402
from edubotics_armlink.transport import READ_TIMEOUT_S, Transport  # noqa: E402
from edubotics_boardproto import convert, frame, pack, texts_de, unpack  # noqa: E402

HEARTBEAT_NS = 50_000_000
GOAL_BLOCK_ADDR = 41
MAX_PUMPS = 1_000_000          # far beyond any scenario: past it the client is stuck in time


class LinkSerial(S.SoftBoardSerial):
    """The soft board's port with ``host_filter(name, fields)``: while set, every host frame passes it and goes
    on with the fields it answers (as they are, or changed), or is lost on the wire when it answers None."""

    def __init__(self, sb, timeout):
        super().__init__(sb, timeout)
        self.host_filter = None
        self._decoder = frame.StreamDecoder()

    def write(self, data):
        if self.host_filter is None:
            return super().write(data)
        out = bytearray()
        for packet in self._decoder.feed(bytes(data)):
            name, fields = unpack(packet)
            fields = self.host_filter(name, fields)
            if fields is not None:
                out += frame.encode_frame(pack(name, fields, packet.seq))
        if out:
            self.sb.link_rx(bytes(out))
        return len(data)


class RailRig:
    """One soft board with the V1 at ``pose``, the board client and the rail."""

    def __init__(self, pose, torque_on=True):
        ticks = [convert.rad_to_tick(q, s) for q, s in zip(pose, convert.JOINT_SIGNS)]
        self.bus = fs.v1_arm(present=ticks)
        self.sb = S.SoftBoard(self.bus)
        self.clock = self.sb.host_clock()
        self.states = []
        self.aborts = []
        self.port = LinkSerial(self.sb, READ_TIMEOUT_S)
        self.client = bc.BoardClient(Transport(self.port, self.clock), clock=self.clock, on_state=self._on_state)
        self.rail = R.Rail(self.client)
        self.rail.on_abort = self.aborts.append
        result = self.client.connect()
        if result.code != "ok":
            raise RuntimeError(f"the soft board refused the session: {result.code}")
        self._next_hb = None
        self.heartbeat()
        self.run_until(lambda: self.states)            # an order names the stops a reading told of
        if torque_on:
            done = self.command("ENERGISE")
            if done.code != "ok":
                raise RuntimeError(f"ENERGISE was refused: {done.code}")
        self.run_for(0.05)

    def _on_state(self, received):
        self.states.append(received)
        self.rail.on_state(received)

    def heartbeat(self):
        self.client.heartbeat()
        self._next_hb = self.clock.monotonic_ns() + HEARTBEAT_NS

    def _step(self):
        self.client.pump()
        if self._next_hb is not None and self.clock.monotonic_ns() >= self._next_hb:
            self.heartbeat()

    def run_until(self, done, limit_s=10.0) -> bool:
        end = self.clock.monotonic_ns() + int(limit_s * 1e9)
        for _ in range(MAX_PUMPS):
            if done():
                return True
            if self.clock.monotonic_ns() >= end:
                return False
            self._step()
        raise RuntimeError("the client loops without simulated time moving")

    def run_for(self, seconds: float) -> None:
        end = self.clock.monotonic_ns() + int(seconds * 1e9)
        self.run_until(lambda: self.clock.monotonic_ns() >= end, limit_s=seconds + 1.0)

    def command(self, name, fields=None):
        pending = self.client.submit(name, fields)
        self.run_until(lambda: pending.done)
        return pending.result

    # ── what the board did ─────────────────────────────────────────────────
    def base_of(self, pending) -> int:
        """The board time of the cycle that applied the command of ``pending`` — for a JUMP, its base: the
        first STATE whose ``last_cmd_id`` reflects it (runs until there is one)."""
        def reflects(received):
            return R.applied(pending.cmd_id, received.fields["last_cmd_id"])
        self.run_until(lambda: any(reflects(s) for s in self.states))
        return next(s.fields["board_us"] for s in self.states if reflects(s))

    def board_time_of(self, sim_us: int) -> int:
        """The board time of a simulated time (the board's clock restarts at every reset)."""
        return sim_us - (self.sb.clock.now_us - self.sb.now_us)

    def goal_writes(self) -> list:
        """``[(board µs, servo id, tick)]`` of every goal block written on the bus, in order."""
        out = []
        for w in self.bus.write_log:
            if w.addr == GOAL_BLOCK_ADDR and len(w.data) >= 3:
                out.append((self.board_time_of(w.t_us), w.sid,
                            fs.from_sign_magnitude(w.data[1] | (w.data[2] << 8), 15)))
        return out

    def goal_at(self, board_us: int, writes=None) -> list:
        """Each servo's last written goal at board time ``board_us`` (None for a servo never written)."""
        goals = {}
        for t, sid, tick in (self.goal_writes() if writes is None else writes):
            if t > board_us:
                break
            goals[sid] = tick
        return [goals.get(sid) for sid in range(1, 7)]

    def traj_frames_sent(self, since=0) -> list:
        """The TRAJ frames the board received since index ``since`` of its received-frame log."""
        return [f for _t, n, f, _s in self.sb.host_frames[since:] if n == "TRAJ"]

    def close(self):
        self.sb.close()


# ── the oracle ─────────────────────────────────────────────────────────────
def driver_message(joint_names, points):
    """The ``JointTrajectory`` the driver's ``_trajectory_cb`` reads, from ``[(positions, sec, nanosec)]``."""
    return types.SimpleNamespace(joint_names=list(joint_names), points=[
        types.SimpleNamespace(positions=list(pos), time_from_start=types.SimpleNamespace(sec=sec, nanosec=ns))
        for pos, sec, ns in points])


def rail_message(points):
    """The same points as the arm link receives them: ``(t_s, positions)``, ``t_s = sec + nanosec·1e-9`` as the
    driver computes it."""
    return [(sec + ns * 1e-9, list(pos)) for pos, sec, ns in points]


class _CaptureBus:
    def __init__(self):
        self.payload = None

    def sync_write(self, addr, payload):
        self.payload = dict(payload)


class DriverRail:
    """Today's driver's command rail with the torque, the bus fault and the measured pose given."""

    def __init__(self, measured, torque_on=True, bus_fault=False):
        self.h = dh.DriverHarness(fs.SimClock())
        self.bus = _CaptureBus()
        self.node = self.h.node(self.bus, torque_on=torque_on, bus_fault=bus_fault)
        self.node._last_positions = None if measured is None else list(measured)
        # The driver logs a limp or bus-fault refusal at most once per 5 s; this is its first one.
        self.node._limp_log_last = self.node._fault_log_last = -math.inf

    def receive(self, joint_names, points) -> str:
        """The code the driver's callback answers the message with: ``ok`` when it installed it, else the
        code whose sentence is the warning it logged (none for an empty message: ``empty_trajectory``)."""
        before, warned = self.node._traj_gen, len(self.node.warnings)
        self.node._trajectory_cb(driver_message(joint_names, points))
        if self.node._traj_gen != before:
            return "ok"
        warnings = self.node.warnings[warned:]
        if not warnings:
            return "empty_trajectory"
        for code in ("torque_off", "bus_fault", "non_finite"):
            if warnings == [texts_de.sentence(code)]:
                return code
        if warnings == [texts_de.sentence("unknown_joints", names=list(joint_names))]:
            return "unknown_joints"
        raise AssertionError(f"a driver warning no code's sentence matches: {warnings}")

    @property
    def installed(self):
        return self.node._traj_points

    def write_ticks(self, q) -> list:
        """The goal ticks the driver's ``_write_targets`` writes for the sample ``q``."""
        self.node._write_targets(q)
        return [self.h.fb.from_le16(block[1], block[2]) for _sid, block in sorted(self.bus.payload.items())]

    def goal(self, tau_us: int) -> list:
        """What the driver's write loop writes ``tau_us`` after it installed the trajectory."""
        return self.write_ticks(self.h.ns["interpolate_trajectory"](self.installed, tau_us / 1e6))
