# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The engine ⇄ arm-link IPC: the pre-connected pipe, its frames and the arm link's outbound queue (spec B, B14;
main spec §8.2, §8.9; appendix protocol §3.8; FX-E1, FX-E4, D-B21).

**The channel.** The station creates ONE duplex pipe (``multiprocessing.Pipe``: a socketpair on POSIX, one
named-pipe instance connected at once on Windows), hands one end to each child by handle inheritance and closes
its own copies. ``connection_from_handle`` wraps the inherited number — a ``Connection`` over the socket's file
descriptor, a ``PipeConnection`` over the Windows handle — and refuses (``HandleError``: exit 3) a number that is
not a connected stream socket or a pipe. Nothing here creates a name, a listener or an authkey: no third process
can reach the arm link.

**Frames.** Every message is one ``send_bytes`` of ``header ‖ payload ‖ crc32`` with the IPC header (fver,
type, seq, u32 length; ``frame.encode_ipc``), the codec generated from ``bp_schema``. ``I_REQUEST`` and
``I_REPLY`` carry an op-specific tail the schema declares opaque; its layouts are here (``OPS``, below), once,
for both ends of the pipe — the engine's ``ArmLinkClient`` and the arm link run the same module, and
``IPC_VERSION`` must be equal on both sides.

**Reading with deadlines** (``FrameReader``, the arm link's side). A frame, once begun, must complete within
``FRAME_COMPLETE_S`` (2.0 s): the reader marks the frame begun the moment ``poll`` first reports data and clears
the mark when ``recv_bytes`` returns it whole; the arm link's supervisor reads the mark on its own clock and
exits 4 when it is older than the deadline — a reader thread stuck in ``recv_bytes`` behind a half frame cannot
be woken, and the process's exit frees the COM ports, which the station's restart needs. Only CPython's public
``poll``/``recv_bytes`` are used, so the rule is the same over a socket and a Windows message-mode pipe.

**The outbound queue** (``Outbound``, FX-E4). ONE sender thread owns the send side (CPython's Windows
``PipeConnection`` refuses a second concurrent ``send_bytes`` with ``ValueError``); the board reader, the leader
relay and every other thread only ``put``, which never blocks. At most ``IPC_OUT_QUEUE_ITEMS`` items wait —
≥ 5 s of 100 Hz follower + 100 Hz leader + 10 Hz health; when it is full the oldest ``I_FOLLOWER``,
``I_LEADER`` or ``I_HEALTH`` is dropped (never an event, a reply, a link or a teleop state), counted, and one
``I_EVENT ipc_overflow`` is queued per overflow episode (an episode ends when the queue has drained). The
sender encodes each item when it sends it, so ``I_HEALTH``'s ``partial_samples`` and ``ipc_dropped`` count
everything since the previous I_HEALTH that was really SENT: a dropped I_HEALTH loses no count. A body the
sender took counts as in flight until it reports ``sent()``; ``idle()`` (nothing queued, nothing in flight) is
when the process may end after ``shutdown``.

``I_CURRENTS`` (a bench image's alone, for its records) stands beside that queue and not in it: the newest
``CURRENTS_KEPT`` wait there, and one is sent only while the queue is empty. So through a pipe that is too slow every
other message leaves when it left without them, none is dropped for them, and what is lost is currents. What has left
stands in the pipe in its order: an app that reads fewer than about 300 messages a second gets its samples a quarter of a
second old.

**The in-process pipe** (``in_process_pair``) is the same surface for logic tests (FX-E3): a blocking pair for
real threads (``capacity_bytes`` makes ``send_bytes`` block like a full pipe) and a non-blocking one for the
single-threaded injected-clock rigs (``recv_bytes`` raises ``BlockingIOError`` instead of waiting).
"""

from __future__ import annotations

import collections
import json
import math
import os
import socket
import stat
import struct
import sys
import threading
from typing import Optional

from edubotics_boardproto import _generated as G
from edubotics_boardproto import codes, frame, pack, unpack

from . import clock as _clock

IPC_VERSION = G.IPC_VERSION
IPC_MAX_PAYLOAD = G.IPC_MAX_PAYLOAD
IPC_MAX_BODY = G.IPC_HEADER_SIZE + IPC_MAX_PAYLOAD + G.CRC_SIZE
IPC_HELLO_WAIT_S = 120.0            # the first valid I_HELLO (main spec §8.2)
FRAME_COMPLETE_S = 2.0              # a frame, once begun, completes within this
IPC_OUT_QUEUE_ITEMS = 1200          # ≥ 5 s × (100 + 100 + 10) Hz, plus events (FX-E4)
CURRENTS_KEPT = 100                 # 1 s of them
ARMLINK_VERSION = "b14-dev"         # I_HELLO_ACK armlink_version (char[16]); dev IPC 0.x until B18
REFUSED_VERSION = 0                 # I_HELLO_ACK ipc_version of a refused (second) hello: never a real version
DROPPABLE = frozenset({"I_FOLLOWER", "I_LEADER", "I_HEALTH"})
U16_MAX = 0xFFFF
_NS_PER_S = 1_000_000_000

FW_PIECE = 4096                     # fw_update_data: at most a flash sector of the image in one request

OPS = dict(G.ENUMS["ipc_op"])        # name → number (appendix protocol §3.8)
OP_NAMES = {number: name for name, number in OPS.items()}


class HandleError(OSError):
    """The inherited number is not a usable pipe end (exit 3)."""


class FrameTooLarge(OSError):
    """A peer sent a frame beyond ``IPC_MAX_BODY``: the stream cannot be trusted any more (exit 4)."""


# ── the inherited end ────────────────────────────────────────────────────────
def connection_from_handle(number: int):
    """The ``multiprocessing.connection`` connection over an inherited end (main spec §8.2)."""
    from multiprocessing import connection as mpc  # noqa: PLC0415 - only a real process wraps a handle

    if sys.platform == "win32":
        import _winapi  # noqa: PLC0415 - Windows only

        try:
            _winapi.PeekNamedPipe(number)             # fails on anything that is not a pipe
        except OSError as exc:
            raise HandleError(f"handle {number} is not a pipe: {exc}") from exc
        return mpc.PipeConnection(number)
    try:
        mode = os.fstat(number).st_mode
    except OSError as exc:
        raise HandleError(f"fd {number} is not open: {exc}") from exc
    if not stat.S_ISSOCK(mode):
        raise HandleError(f"fd {number} is not a socket")
    probe = socket.socket(fileno=number)
    try:
        if probe.type != socket.SOCK_STREAM:
            raise HandleError(f"fd {number} is not a stream socket")
        try:
            probe.getpeername()                        # a listening or unconnected socket has no peer
        except OSError as exc:
            raise HandleError(f"fd {number} is not connected: {exc}") from exc
    finally:
        probe.detach()
    return mpc.Connection(number)


# ── messages ─────────────────────────────────────────────────────────────────
def encode(name: str, fields: dict, seq: int = 0) -> bytes:
    """One IPC body for ``send_bytes``."""
    return frame.encode_ipc(pack(name, fields, seq & 0xFFFF))


def decode(body: bytes):
    """``(name, fields)`` of one IPC body; ``frame.FrameError`` or ``G.MessageError`` on a bad one."""
    return unpack(frame.decode_ipc(body), "ipc")


# ── the op payloads (the opaque tail of I_REQUEST and I_REPLY) ───────────────
_TRAJ_HEAD = struct.Struct("<IBBB")
_U8 = struct.Struct("<B")
_U16 = struct.Struct("<H")
_U32 = struct.Struct("<I")
_FW_BEGIN = struct.Struct("<I32sI")
_POINT_HEAD = struct.Struct("<dB")
_NAME_MAX = 32
_PREP = struct.Struct("<6d6dddB6d")
_RING_ITEM_SIZE = G.min_size("DIAG_STATE_RING_ITEM")
_OP_FIXED = {"torque_off": (_U8, ("value",)), "mode": (struct.Struct("<BI"), ("value", "stops")), "stop": (_U8, ("value",)),
             "clear_latch": (struct.Struct("<HI"), ("value", "stops")), "energise": (_U32, ("stops",)),
             "teleop_on": (_U32, ("stops",)), "config": (struct.Struct("<Bi"), ("key", "value"))}


class OpError(ValueError):
    """An op payload that does not parse."""


def _name_bytes(name) -> bytes:
    """A joint name on the wire: ASCII of at most 32 bytes. A name that cannot be one of the arm's joints (not
    ASCII, longer) travels as the empty name, which matches no joint either: the driver's verdict is unchanged."""
    try:
        raw = str(name).encode("ascii")
    except UnicodeEncodeError:
        return b""
    return raw if len(raw) <= _NAME_MAX else b""


def encode_traj(joint_names, points, stops: int, flags: int = 0, purpose: int = 0) -> bytes:
    """The traj request payload: the stops its sender knew of, flags, purpose, the names, every point with every position
    (revision 9: ``n_pos`` independent of ``n_names``). ``ValueError`` beyond 255 names or positions, or 65 535 points."""
    names = list(joint_names)
    if len(names) > 255 or len(points) > 0xFFFF:
        raise ValueError("too many names or points")
    out = bytearray(_TRAJ_HEAD.pack(stops, flags, purpose, len(names)))
    for name in names:
        raw = _name_bytes(name)
        out += _U8.pack(len(raw)) + raw
    out += _U16.pack(len(points))
    for t_s, positions in points:
        positions = list(positions)
        if len(positions) > 255:
            raise ValueError("too many positions in a point")
        out += _POINT_HEAD.pack(float(t_s), len(positions))
        out += struct.pack(f"<{len(positions)}d", *(float(v) for v in positions))
    return bytes(out)


def decode_traj(payload: bytes):
    """``(stops, flags, purpose, joint_names, points)``; ``OpError`` on a payload that does not parse whole."""
    try:
        stops, flags, purpose, n_names = _TRAJ_HEAD.unpack_from(payload, 0)
        at = _TRAJ_HEAD.size
        names = []
        for _ in range(n_names):
            (length,) = _U8.unpack_from(payload, at)
            at += 1
            if length > _NAME_MAX or at + length > len(payload):
                raise OpError("a joint name runs past the payload")
            names.append(payload[at:at + length].decode("ascii"))
            at += length
        (n_points,) = _U16.unpack_from(payload, at)
        at += 2
        points = []
        for _ in range(n_points):
            t_s, n_pos = _POINT_HEAD.unpack_from(payload, at)
            at += _POINT_HEAD.size
            positions = list(struct.unpack_from(f"<{n_pos}d", payload, at))
            at += 8 * n_pos
            points.append((t_s, positions))
    except (struct.error, UnicodeDecodeError) as exc:
        raise OpError(f"traj payload: {exc}") from exc
    if at != len(payload):
        raise OpError("traj payload: bytes beyond the last point")
    return stops, flags, purpose, names, points


def encode_op_fields(op: str, fields: dict) -> bytes:
    """The request payload of a fixed-layout op (appendix protocol §3.8: "others as §3.2")."""
    if op not in _OP_FIXED:
        return b""
    layout, names = _OP_FIXED[op]
    return layout.pack(*(fields[name] for name in names))


def decode_op_fields(op: str, payload: bytes) -> dict:
    if op not in _OP_FIXED:
        return {}
    layout, names = _OP_FIXED[op]
    try:
        return dict(zip(names, layout.unpack_from(payload, 0)))
    except struct.error as exc:
        raise OpError(f"{op} payload: {exc}") from exc


def encode_fw_begin(size: int, sha256: bytes, build_number: int) -> bytes:
    return _FW_BEGIN.pack(size, bytes(sha256), build_number)


def decode_fw_begin(payload: bytes):
    if len(payload) != _FW_BEGIN.size:
        raise OpError(f"fw_update_begin payload of {len(payload)} bytes")
    return _FW_BEGIN.unpack(payload)


def encode_fw_data(offset: int, piece: bytes) -> bytes:
    return _U32.pack(offset) + bytes(piece)


def decode_fw_data(payload: bytes):
    if not _U32.size < len(payload) <= _U32.size + FW_PIECE:
        raise OpError(f"fw_update_data payload of {len(payload)} bytes")
    return _U32.unpack_from(payload)[0], payload[_U32.size:]


def _nan6(values) -> list:
    return [math.nan] * 6 if values is None else [float(v) for v in values]


def encode_prepare(follower_q, leader_q, follower_age_s, leader_age_s, leader_ok, leader_speed) -> bytes:
    """The teleop_prepare reply payload (revision 10: ``leader_speed f64[6]``); NaN for what has no value."""
    return _PREP.pack(*_nan6(follower_q), *_nan6(leader_q), _float(follower_age_s), _float(leader_age_s),
                      1 if leader_ok else 0, *_nan6(leader_speed))


def _float(value) -> float:
    return math.nan if value is None else float(value)


def decode_prepare(payload: bytes):
    """``(follower_q, leader_q, follower_age_s, leader_age_s, leader_ok, leader_speed, rest)``, NaN → None."""
    if len(payload) < _PREP.size:
        raise OpError("teleop_prepare reply too short")
    v = _PREP.unpack_from(payload, 0)

    def six(values):
        return None if all(math.isnan(x) for x in values) else list(values)

    def one(value):
        return None if math.isnan(value) else value

    return (six(v[0:6]), six(v[6:12]), one(v[12]), one(v[13]), bool(v[14]), six(v[15:21]),
            payload[_PREP.size:])


def encode_ring(items) -> bytes:
    """The read_state_ring reply: ``n u16`` then each DIAG_STATE_RING_ITEM payload."""
    out = bytearray(_U16.pack(len(items)))
    for item in items:
        out += G.encode("DIAG_STATE_RING_ITEM", item)[1]
    return bytes(out)


def decode_ring(payload: bytes):
    try:
        (n,) = _U16.unpack_from(payload, 0)
    except struct.error as exc:
        raise OpError("read_state_ring reply too short") from exc
    items, at = [], 2
    for _ in range(n):
        chunk = payload[at:at + _RING_ITEM_SIZE]
        if len(chunk) != _RING_ITEM_SIZE:
            raise OpError("read_state_ring reply truncated")
        items.append(G.decode(G.TYPE_DIAG_STATE_RING_ITEM, chunk, "board")[1])
        at += _RING_ITEM_SIZE
    return items, payload[at:]


def encode_hello_ack(fields: dict) -> bytes:
    """The fw_info reply: the session's HELLO_ACK payload as the board sent it."""
    return G.encode("HELLO_ACK", fields)[1]


def decode_hello_ack(payload: bytes):
    size = G.min_size("HELLO_ACK")
    return G.decode(G.TYPE_HELLO_ACK, payload[:size], "board")[1], payload[size:]


def with_params(payload: bytes, params: Optional[dict]) -> bytes:
    """A reply's op payload followed by the parameters of its German sentence (``u16`` length + JSON; empty:
    none). The arm link knows what the sentence needs — the newest STATE, a partial one too, the HELLO_ACK — the
    engine's client renders it with ``texts_de`` (main spec §8.3 ``sentence_de``)."""
    raw = b"" if not params else json.dumps(params, separators=(",", ":")).encode("utf-8")
    if len(raw) > U16_MAX:
        raw = b""
    return payload + _U16.pack(len(raw)) + raw


def split_params(rest: bytes) -> dict:
    """The sentence parameters after an op payload (``{}`` when there are none or they do not parse)."""
    if len(rest) < 2:
        return {}
    (n,) = _U16.unpack_from(rest, 0)
    try:
        value = json.loads(rest[2:2 + n].decode("utf-8")) if n else {}
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


# ── reading with deadlines (the arm link's side) ─────────────────────────────
class FrameWatch:
    """When the frame now being received began (None: no frame is in flight)."""

    def __init__(self):
        self.begun_ns: Optional[int] = None

    def overdue(self, now_ns: int) -> bool:
        begun = self.begun_ns
        return begun is not None and now_ns - begun >= int(FRAME_COMPLETE_S * _NS_PER_S)


class FrameReader:
    """One frame at a time from the engine's end: ``on_frame(body, arrival_ns)`` with the arm link's stamp,
    taken right after ``recv_bytes`` returns. ``empty_ns``: when nothing was in the pipe the last time. Whatever is read now
    was sent after it, however long this process stood still in between. ``on_empty()`` is told each time."""

    def __init__(self, conn, clock, on_frame, watch: FrameWatch, on_empty=lambda: None):
        self._conn = conn
        self._clock = clock
        self._on_frame, self._on_empty = on_frame, on_empty
        self._watch = watch
        self.empty_ns = clock.monotonic_ns()

    def read_once(self, timeout_s: float) -> bool:
        """Wait at most ``timeout_s`` for data; True when a whole frame was delivered. Raises ``EOFError`` when
        the engine's end is closed (on Windows ``poll`` says so itself, by a ``BrokenPipeError``) and
        ``FrameTooLarge`` on a frame beyond ``IPC_MAX_BODY``."""
        try:
            if self._watch.begun_ns is None:
                looked_ns = self._clock.monotonic_ns()
                if not self._conn.poll(0):
                    self.empty_ns = looked_ns
                    self._on_empty()
                    if timeout_s <= 0 or not self._conn.poll(timeout_s):
                        return False
                self._watch.begun_ns = self._clock.monotonic_ns()
            body = self._conn.recv_bytes(IPC_MAX_BODY)
        except BlockingIOError:
            return False                    # the in-process pipe's half frame: the mark stays
        except OSError as exc:
            if isinstance(exc, (EOFError, BrokenPipeError, ConnectionResetError)):
                raise EOFError("the engine's end is closed") from exc
            if "bad message length" in str(exc):
                raise FrameTooLarge(str(exc)) from exc
            raise
        arrival = self._clock.monotonic_ns()
        self._watch.begun_ns = None
        self._on_frame(bytes(body), arrival)
        return True


# ── the outbound queue (the arm link's side) ─────────────────────────────────
class Outbound:
    """The bounded queue in front of the one sender thread (see the module docstring)."""

    def __init__(self, capacity: int = IPC_OUT_QUEUE_ITEMS, clock=_clock.SYSTEM):
        self.capacity = capacity
        self._clock = clock
        self._cond = threading.Condition()
        self._items = collections.deque()
        self._currents = collections.deque(maxlen=CURRENTS_KEPT)
        self._overflowing = False
        self._closed = False
        self._partial = 0                  # partial board STATEs since the last I_HEALTH SENT
        self._dropped = 0                  # items dropped since the last I_HEALTH SENT
        self._in_flight = 0                # taken by the sender, not yet reported ``sent``
        self._seq = 0
        self.stats = {"queued": 0, "sent": 0, "dropped": 0, "overflow_events": 0, "partial_samples": 0}

    def put(self, name: str, fields: dict) -> None:
        """Queue one message; never blocks (see the module docstring)."""
        with self._cond:
            if self._closed:
                return
            if name == "I_CURRENTS":
                self._currents.append((name, fields))
                self._cond.notify()
                return
            if len(self._items) >= self.capacity:
                self._drop_oldest()
                if not self._overflowing:          # one event per episode; it takes a place of its own
                    self._overflowing = True
                    self.stats["overflow_events"] += 1
                    self._drop_oldest()
                    self._items.append(("I_EVENT", armlink_event("ipc_overflow", self._clock.monotonic_ns())))
            self._items.append((name, fields))
            self.stats["queued"] += 1
            self._cond.notify()

    def _drop_oldest(self) -> None:
        """The oldest I_FOLLOWER, I_LEADER or I_HEALTH goes (none: the queue may exceed its bound by the messages
        that are never dropped, which are few)."""
        for i, (name, _fields) in enumerate(self._items):
            if name in DROPPABLE:
                del self._items[i]
                self._dropped += 1
                self.stats["dropped"] += 1
                return

    def count_partial(self) -> None:
        """A board STATE with ``missed_mask ≠ 0``, never forwarded (FX-E2)."""
        with self._cond:
            self._partial += 1
            self.stats["partial_samples"] += 1

    def __len__(self) -> int:
        with self._cond:
            return len(self._items)

    def idle(self) -> bool:
        """Nothing queued and nothing in the sender's hands: every message taken was reported ``sent``. Currents that still
        wait hold no process up."""
        with self._cond:
            return not self._items and self._in_flight == 0

    def sent(self) -> None:
        """The sender is done with the body it took (written, or failed)."""
        with self._cond:
            self._in_flight = max(0, self._in_flight - 1)

    def take(self, timeout_s: Optional[float] = None):
        """The next body to send (encoded now), or None when nothing came within ``timeout_s`` or the queue is
        closed and empty. The taker reports ``sent()`` once it is written."""
        with self._cond:
            if not self._items and not self._currents and timeout_s != 0 and not self._closed:
                self._cond.wait(timeout_s)
            if not self._items and not self._currents:
                return None
            name, fields = (self._items or self._currents).popleft()
            if not self._items:
                self._overflowing = False
            if name == "I_HEALTH":
                fields = dict(fields, partial_samples=min(self._partial, U16_MAX),
                              ipc_dropped=min(self._dropped, U16_MAX))
                self._partial = self._dropped = 0
            seq, self._seq = self._seq, (self._seq + 1) & 0xFFFF
            self._in_flight += 1
        self.stats["sent"] += 1
        return encode(name, fields, seq)

    def close(self) -> None:
        with self._cond:
            self._closed = True
            self._cond.notify_all()


def armlink_event(code: str, arrival_ns: int, data=(0, 0, 0, 0), joint_mask: int = 0) -> dict:
    """The fields of an arm-link I_EVENT (``source`` 2, ``board_us`` 0)."""
    return {"board_us": 0, "arrival_mono_ns": arrival_ns, "code": codes.BY_NAME[code].value,
            "source": G.ENUMS["event_source"]["armlink"], "joint_mask": joint_mask, "cmd_id": 0, "data": list(data)}


# ── the in-process pipe (logic tests, FX-E3) ─────────────────────────────────
class _Shared:
    def __init__(self, capacity_bytes):
        self.cond = threading.Condition()
        self.capacity = capacity_bytes
        self.queues = (collections.deque(), collections.deque())
        self.sizes = [0, 0]
        self.closed = [False, False]
        self.partial = [False, False]      # a frame begun towards side i that never completes


class InProcessEnd:
    """One end of an in-process duplex pipe with ``multiprocessing.connection``'s surface."""

    def __init__(self, shared: _Shared, side: int, blocking: bool):
        self._s = shared
        self._side = side
        self._blocking = blocking

    @property
    def _peer(self) -> int:
        return 1 - self._side

    def send_bytes(self, data) -> None:
        data = bytes(data)
        s = self._s
        with s.cond:
            if s.closed[self._side]:
                raise OSError("handle is closed")
            while (self._blocking and s.capacity is not None and s.sizes[self._peer] + len(data) > s.capacity
                   and s.queues[self._peer] and not s.closed[self._peer]):
                s.cond.wait()
            if s.closed[self._peer]:
                raise BrokenPipeError("the other end is closed")
            s.queues[self._peer].append(data)
            s.sizes[self._peer] += len(data)
            s.cond.notify_all()

    def poll(self, timeout: Optional[float] = 0.0) -> bool:
        s = self._s
        with s.cond:
            if self._ready():
                return True
            if self._blocking and timeout != 0.0:
                s.cond.wait_for(self._ready, timeout)
            return self._ready()

    def _ready(self) -> bool:
        s = self._s
        return bool(s.queues[self._side]) or s.partial[self._side] or s.closed[self._peer] or s.closed[self._side]

    def recv_bytes(self, maxlength: Optional[int] = None) -> bytes:
        s = self._s
        with s.cond:
            while True:
                if s.closed[self._side]:
                    raise OSError("handle is closed")
                queue = s.queues[self._side]
                if queue:
                    data = queue.popleft()
                    s.sizes[self._side] -= len(data)
                    s.cond.notify_all()
                    if maxlength is not None and len(data) > maxlength:
                        raise OSError("bad message length")
                    return data
                if s.closed[self._peer]:
                    raise EOFError
                if not self._blocking:
                    raise BlockingIOError("no whole message yet")
                s.cond.wait()

    def begin_frame(self) -> None:
        """A frame towards the other end begins and never completes (a half frame)."""
        with self._s.cond:
            self._s.partial[self._peer] = True
            self._s.cond.notify_all()

    def queued_bytes(self) -> int:
        """Bytes sent to this end and not read yet."""
        with self._s.cond:
            return self._s.sizes[self._side]

    def close(self) -> None:
        with self._s.cond:
            self._s.closed[self._side] = True
            self._s.cond.notify_all()

    @property
    def closed(self) -> bool:
        return self._s.closed[self._side]


def in_process_pair(blocking: bool = True, capacity_bytes: Optional[int] = None):
    """Two connected ends; ``capacity_bytes`` bounds what waits unread at each end (``send_bytes`` then blocks,
    as on a full pipe; never below one message)."""
    shared = _Shared(capacity_bytes)
    return InProcessEnd(shared, 0, blocking), InProcessEnd(shared, 1, blocking)
