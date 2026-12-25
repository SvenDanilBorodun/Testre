# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The arm link end to end on one injected time line (spec B, B14; dev/CI only, never shipped).

``TeleopRig`` is the world B14's logic tests run in: the fake engine is the real ``ArmLinkClient`` without
threads, the arm link the real ``ArmLink`` core, stepped on the same thread; the follower is the soft board (the
firmware core with the kernel) on the simulated V1, the leader a simulated bus (ids 11–16) behind a
``FakeSerial``. One clock: the soft board's. The leader's bus is on a ``BoardDrivenClock``, so a leader read that
takes a millisecond runs the board through that millisecond too (two devices, one time line, neither stepping the
other's clock past it).

``step`` is one turn of the world: the engine's writer and reader, the engine's timers (``heartbeats`` at 20 Hz,
``setpoint_hz`` setpoints of ``setpoint_q``), the frames the arm link received, its queued requests (never nested),
one read of the board's port (at most ``quantum_s``), the relay when its tick is due, the supervisor's timers,
and — unless ``engine_paused`` — the arm link's outbound queue onto the pipe. A paused engine still sends (its
heartbeat timer runs) but reads nothing: its full pipe holds the arm link's sender, as on a real pipe. A request
the engine makes from the test waits by stepping the world; a PREPARE's 10 ms waits step it too (``sleep``).

**The other threads run while a request waits.** In the process the request worker waits for the board's answer
while the IPC reader, the relay, the sender and the timers go on. Here a request's wait pumps the board client, so
the rig hooks that pump: while a request is being answered each pump also runs the world's other parts — the
engine's timers and pipe, the frames the arm link received, the relay, the supervisor's timers and the outbound
queue (never the requests again, never a second board read). ``after(delay_s, fn)`` runs ``fn`` at a moment of
simulated time, also inside such a wait; ``board_paused`` keeps the host from reading the board (its STATEs age, the
board runs on); ``stand_still`` takes the whole process's processor away; ``raw_request`` puts an ``I_REQUEST`` on the pipe the way the engine's client would, and
``raw_reply`` reads its answer.

What the tests read: the engine's callbacks (``followers``, ``leaders``, ``healths``, ``events``, ``link_states``,
``teleop_states``), the board's received frames (``board_frames``), the goal blocks written on the follower's bus
(``goal_writes``) and every packet the leader's bus saw (``leader_packets``).
"""

from __future__ import annotations

import heapq
import itertools
import math
import os
import sys

from . import feetech_sim as fs
from . import softboard as S

_ARMLINK = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "armlink"))
if _ARMLINK not in sys.path:
    sys.path.insert(0, _ARMLINK)

from edubotics_armlink import client as C  # noqa: E402
from edubotics_armlink import ipc  # noqa: E402
from edubotics_armlink import leader as L  # noqa: E402
from edubotics_armlink import leader_bus as lb  # noqa: E402
from edubotics_armlink import link as K  # noqa: E402
from edubotics_armlink.discovery import LeaderLink  # noqa: E402
from edubotics_armlink.transport import Transport  # noqa: E402
from edubotics_boardproto import _generated as G  # noqa: E402
from edubotics_boardproto import arm_spec_gen as spec  # noqa: E402
from edubotics_boardproto import convert, frame, pack, unpack  # noqa: E402

from .armlink_rig import GOAL_BLOCK_ADDR, LinkSerial  # noqa: E402

POSE = [0.1, 0.95, 1.05, -0.4, 0.1, 0.6]       # well inside every window (radians, follower joint order)
HEARTBEAT_S = 0.05
MAX_STEPS = 5_000_000


class BoardDrivenClock:
    """A ``SimClock`` for a second simulated bus on the soft board's time line: reading it reads the board's clock,
    moving it runs the board through that time (its ticks, its link) first."""

    def __init__(self, sb):
        self.sb = sb

    @property
    def now_us(self) -> int:
        return self.sb.clock.now_us

    def monotonic(self) -> float:
        return self.now_us / 1e6

    def advance(self, dt_us: int) -> None:
        self.advance_to(self.now_us + max(0, int(dt_us)))

    def advance_to(self, t_us: int) -> None:
        if t_us > self.now_us:
            self.sb.advance_to(t_us - (self.sb.clock.now_us - self.sb.now_us))


class _RigClock:
    """The host clock (ns) whose ``sleep`` runs the whole world (a PREPARE's waits)."""

    def __init__(self, rig):
        self._rig = rig

    def monotonic_ns(self) -> int:
        return self._rig.sb.clock.now_us * 1000

    def sleep(self, seconds: float) -> None:
        self._rig.run_for(seconds)


class RigSerial(LinkSerial):
    """The rig's port: ``features_override`` (None: as the board says) rewrites HELLO_ACK ``features`` on the way to
    the host — what a firmware update that switches the tracker on or off looks like to the arm link."""

    def __init__(self, sb, timeout):
        super().__init__(sb, timeout)
        self.failed = False                  # True: the cable is pulled, every read and write raises
        self.held = None                     # a list: what the host writes waits here, on its way to the board
        self.features_override = None
        self._from_board = frame.StreamDecoder()
        self._out = bytearray()

    def write(self, data):
        if self.failed:
            raise OSError("the device was removed")
        if self.held is not None:
            self.held.append(bytes(data))
            return len(data)
        return super().write(data)

    def read(self, size=1):
        if self.failed:
            raise OSError("the device was removed")
        return super().read(size)

    def _pending(self) -> bytearray:
        if self.features_override is None and not self._out:
            return self.sb._unread                               # noqa: SLF001 - the board's outgoing bytes
        raw = bytes(self.sb._unread)                             # noqa: SLF001
        self.sb._unread.clear()                                  # noqa: SLF001
        for packet in self._from_board.feed(raw):
            if packet.type == G.TYPE_HELLO_ACK and self.features_override is not None:
                name, fields = unpack(packet)
                fields["features"] = self.features_override
                packet = pack(name, fields, packet.seq)
            self._out += frame.encode_frame(packet)
        return self._out


def ticks_of(q) -> list:
    return [convert.rad_to_tick(v, s) for v, s in zip(q, convert.JOINT_SIGNS)]


class TeleopRig:
    """The engine, the arm link, the soft board and the leader on one time line (see the module docstring)."""

    def __init__(self, follower_pose=POSE, leader_pose=POSE, *, tracker: bool = False, relay_tick: str = "timer",
                 quantum_s: float = 0.002, energise: bool = True, outbound_capacity: int = ipc.IPC_OUT_QUEUE_ITEMS,
                 sb_kw=None, rediscover=None):
        self.bus = fs.v1_arm(present=ticks_of(follower_pose))
        self.sb = S.SoftBoard(self.bus, tracker=tracker, **(sb_kw or {}))
        self.clock = _RigClock(self)
        self.quantum_s = quantum_s
        self.port = RigSerial(self.sb, quantum_s)
        self.leader_bus = self.leader_port = None
        leader = None
        if leader_pose is not None:
            self.leader_bus = fs.leader_arm(state="provisioned", present=ticks_of(leader_pose),
                                            clock=BoardDrivenClock(self.sb))
            self.leader_port = self.leader_bus.serial(timeout=0.01)
            bus = lb.LeaderBus(Transport(self.leader_port, self.clock), clock=self.clock)
            leader = LeaderLink("leader-sim", bus)
        armlink_end, engine_end = ipc.in_process_pair(blocking=False)
        self.armlink_end, self.engine_end = armlink_end, engine_end
        self.link = K.ArmLink(armlink_end, clock=self.clock, relay_tick=relay_tick,
                              outbound_capacity=outbound_capacity,
                              rediscover=None if rediscover is None else (lambda: rediscover(self)))
        self._scheduled = []
        self._order = itertools.count()
        self._in_others = False
        self.board_paused = False
        self.port_holds = None                  # how much of the board's a port keeps while nobody reads (None: all)
        self.stood_still = 0
        board = self._hook_pump(self.link.board_client_factory(Transport(self.port, self.clock)))
        result = board.connect()
        if result.code != "ok":
            raise RuntimeError(f"the soft board refused the session: {result.code}")
        self.link.attach_follower("follower-sim", board)
        self.link.attach_leader(leader)
        self.followers, self.leaders, self.healths, self.events = [], [], [], []
        self.link_states, self.teleop_states = [], []
        self.engine = C.ArmLinkClient(engine_end, clock=self.clock, threads=False, pump=self.step,
                                      on_follower=self.followers.append, on_leader=self.leaders.append,
                                      on_health=self.healths.append, on_event=self.events.append,
                                      on_link_state=lambda *a: self.link_states.append(a),
                                      on_teleop_state=lambda *a: self.teleop_states.append(a))
        self.heartbeats = True
        self.setpoint_hz = None
        self.setpoint_q = None
        self.engine_paused = False
        self._next_hb = None
        self._next_sp = None
        self.board_heartbeats_ns = []
        connected = self.engine.connect()
        if not connected.ok:
            raise RuntimeError(f"the arm link refused the engine: {connected.code}")
        self.run_for(0.1)
        if energise:
            done = self.engine.energise()
            if not done.ok:
                raise RuntimeError(f"ENERGISE was refused: {done.code}")
            self.run_for(0.05)

    @property
    def board(self):
        """The board client the arm link holds now (a re-discovered one after O3)."""
        return self.link.client

    def new_port_client(self):
        """A fresh port to the same soft board and a connected board client on it (a re-plugged cable)."""
        self.port = RigSerial(self.sb, self.quantum_s)
        client = self._hook_pump(self.link.board_client_factory(Transport(self.port, self.clock)))
        result = client.connect()
        return client, result

    def _hook_pump(self, client):
        """While a request is answered, every pump of ``client`` also runs the world's other threads (see the module
        docstring)."""
        own_pump = client.pump

        def pump():
            own_pump()
            if self.link._in_request and not self._in_others:              # noqa: SLF001 - the worker is waiting
                self._others()

        client.pump = pump
        return client

    def after(self, delay_s: float, fn) -> None:
        """Run ``fn()`` once ``delay_s`` of simulated time has passed (inside a request's wait too)."""
        heapq.heappush(self._scheduled, (self.now_ns() + int(delay_s * 1e9), next(self._order), fn))

    def _run_scheduled(self) -> None:
        while self._scheduled and self._scheduled[0][0] <= self.now_ns():
            heapq.heappop(self._scheduled)[2]()

    def raw_request(self, req: int, op: str, payload: bytes = b"") -> None:
        """An ``I_REQUEST`` on the pipe as the engine's client writes it (``req`` ≥ 9000: never the client's own)."""
        self.engine_end.send_bytes(ipc.encode("I_REQUEST", {"req": req, "op": ipc.OPS[op], "op_payload": payload}))

    def raw_reply(self, req: int):
        """``(code name, detail)`` of the answer to a raw request, or None while there is none."""
        reply = self.engine._replies.pop(req, None)                       # noqa: SLF001 - the client's reply table
        if reply is None:
            return None
        code, detail, _payload = reply
        return K._CODE_NAME.get(code, code), detail                       # noqa: SLF001

    # ── time ───────────────────────────────────────────────────────────────
    def now_ns(self) -> int:
        return self.clock.monotonic_ns()

    def now_s(self) -> float:
        return self.now_ns() / 1e9

    @property
    def relay_paused(self) -> bool:
        return self.link.relay_paused

    @relay_paused.setter
    def relay_paused(self, value: bool) -> None:
        self.link.relay_paused = value

    def step(self) -> None:
        self._run_scheduled()
        self._engine_side()
        self.link.read_ipc()
        self.link.run_requests()
        board = self.link.client
        if board is not None and not board.failed and not self.board_paused:
            board.pump()
        else:
            self.sb.advance_to(self.sb.now_us + int(self.quantum_s * 1e6))   # the board runs on without the host
        self._after_board()

    def _others(self) -> None:
        """What the process's other threads do while the request worker waits (see the module docstring)."""
        self._in_others = True
        try:
            self._run_scheduled()
            self._engine_side()
            self.link.read_ipc()
            self._after_board()
        finally:
            self._in_others = False

    def _engine_side(self) -> None:
        now = self.now_ns()
        if self.heartbeats:
            if self._next_hb is None or now >= self._next_hb:
                self.engine.heartbeat(0.01)
                self._next_hb = now + int(HEARTBEAT_S * 1e9)
        else:
            self._next_hb = None
        if self.setpoint_hz and self.setpoint_q is not None:
            if self._next_sp is None or now >= self._next_sp:
                self.engine.setpoint(self.setpoint_q)
                self._next_sp = now + int(1e9 / self.setpoint_hz)
        self.engine.pump_io(read=not self.engine_paused)       # a paused engine still sends, it does not read

    def _after_board(self) -> None:
        now = self.now_ns()
        if self.link.tick.due(now):
            self.link.relay_tick(now)
        self.link.poll(self.now_ns())
        self.link.supervise(self.now_ns())
        self.link.look_after_the_leader(self.now_ns())
        if not self.engine_paused:
            self.link.flush_outbound()                          # a paused engine's full pipe blocks the sender
            self.engine.pump_io()

    def hold_the_way(self, seconds: float, apart_s: float = 0.0) -> None:
        """What the arm link writes waits on its way to the board for ``seconds`` and comes all at once, or piece by piece
        ``apart_s`` after each other; the other way, the arm link and the board go on."""
        port = self.port
        port.held = []

        def on():
            waited = port.held.pop(0) if apart_s and port.held else b"".join(port.held)
            if apart_s and port.held:
                self.after(apart_s, on)
            else:
                port.held = None
            LinkSerial.write(port, waited)
        self.after(seconds, on)

    def stand_still(self, seconds: float) -> None:
        """The arm link's process gets no processor for ``seconds``. The board, the leader and the engine go on, and what
        they say waits in the ports and in the pipe; ``port_holds`` bytes of the board's are kept, the first ones."""
        end = self.now_ns() + int(seconds * 1e9)
        while self.now_ns() < end:
            self._run_scheduled()
            self._engine_side()
            self.sb.advance_to(self.sb.now_us + int(self.quantum_s * 1e6))
            if self.port_holds is not None:
                del self.sb._unread[self.port_holds:]                    # noqa: SLF001 - a full driver drops what comes
        self.stood_still += 1

    def stand_still_in_a_reading(self, seconds: float, nth: int = 1) -> None:
        """… as the ``nth`` question for the leader's positions from now on is on the line: the servos answer at once, with
        the pose of then, and the answer lies in the port until the process goes on."""
        port, write, asked = self.leader_port, self.leader_port.write, []

        def ask(data):
            written = write(data)
            asked.append(data[4] == fs.SYNC_READ)
            if sum(asked) == nth:
                port.write = write
                self.stand_still(seconds)
            return written

        port.write = ask

    def run_until(self, done, limit_s: float = 10.0) -> bool:
        end = self.now_ns() + int(limit_s * 1e9)
        for _ in range(MAX_STEPS):
            if done():
                return True
            if self.now_ns() >= end:
                return False
            self.step()
        raise RuntimeError("the world loops without simulated time moving")

    def run_for(self, seconds: float) -> None:
        end = self.now_ns() + int(seconds * 1e9)
        self.run_until(lambda: self.now_ns() >= end, limit_s=seconds + 1.0)

    # ── the leader ─────────────────────────────────────────────────────────
    def set_leader_pose(self, q) -> None:
        for sid, tick in zip(spec.LEADER_SERVO_IDS, ticks_of(q)):
            self.leader_bus.force_present(sid, tick)

    def set_leader_ticks(self, ticks) -> None:
        for sid, tick in zip(spec.LEADER_SERVO_IDS, ticks):
            self.leader_bus.force_present(sid, int(tick))

    def leader_packets(self) -> list:
        return list(self.leader_bus.packets)

    def leader_readings(self) -> int:
        """How often the leader's positions were read, by the relay or a PREPARE. A PING reads nothing."""
        return sum(packet.instr == fs.SYNC_READ for packet in self.leader_bus.packets)

    # ── the engine's flow (spec C's, in miniature) ─────────────────────────
    def sync_glide(self, target, duration_s: float = 1.0):
        """The sync glide to ``target`` (follower order, radians): one traj of purpose ``sync_glide``, waited out."""
        state = self.latest_state()
        start = [convert.tick_to_rad(t, s) for t, s in zip(state["pos"], convert.JOINT_SIGNS)]
        points = [(duration_s * k / 10, [a + (b - a) * k / 10 for a, b in zip(start, target)]) for k in range(1, 11)]
        result = self.engine.traj(list(spec.JOINT_NAMES), points, purpose="sync_glide")
        self.run_for(duration_s + 0.3)
        return result

    def activate_teleop(self):
        """PREPARE, the sync glide to the mapped leader, PREPARE again, TELEOP_ON: the ``teleop_on`` Result."""
        prep = self.engine.teleop_prepare()
        if not prep.result.ok:
            return prep.result
        glide = self.sync_glide(prep.leader_action_q)
        if not glide.ok:
            return glide
        prep = self.engine.teleop_prepare()
        if not prep.result.ok:
            return prep.result
        return self.engine.teleop_on()

    # ── what the world shows ───────────────────────────────────────────────
    def teleop_state(self):
        return self.teleop_states[-1] if self.teleop_states else ("off", "ok")

    def latest_state(self) -> dict:
        return self.link._state.fields                                   # noqa: SLF001 - the rig reads its core

    def latch_mask(self) -> int:
        return self.sb.view()["latch"]

    def board_frames(self, name: str, since_s: float = 0.0) -> list:
        """``(sim s, fields)`` of every frame ``name`` the board received at or after ``since_s``."""
        return [(sim / 1e6, f) for _t, n, f, sim in self.sb.host_frames if n == name and sim / 1e6 >= since_s]

    def board_time_of(self, sim_us: int) -> int:
        return sim_us - (self.sb.clock.now_us - self.sb.now_us)

    def goal_writes(self) -> list:
        """``(sim µs, servo id, tick)`` of every goal block written on the follower's bus, in order."""
        out = []
        for w in self.bus.write_log:
            if w.addr == GOAL_BLOCK_ADDR and len(w.data) >= 3:
                out.append((w.t_us, w.sid, fs.from_sign_magnitude(w.data[1] | (w.data[2] << 8), 15)))
        return out

    def goal_ticks(self) -> list:
        """Each servo's goal register now."""
        return [self.bus.servo(sid).goal() for sid in spec.SERVO_IDS]

    def follower_q(self) -> list:
        return [convert.tick_to_rad(self.bus.servo(sid).present(), s)
                for sid, s in zip(spec.SERVO_IDS, convert.JOINT_SIGNS)]

    def close(self) -> None:
        self.sb.close()


def rad(ticks) -> list:
    return [convert.tick_to_rad(t, s) for t, s in zip(ticks, convert.JOINT_SIGNS)]


def finite(values) -> bool:
    return all(math.isfinite(v) for v in values)


__all__ = ["POSE", "TeleopRig", "BoardDrivenClock", "ticks_of", "rad", "finite", "L"]
