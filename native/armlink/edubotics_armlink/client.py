# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The engine's side of the arm link: ``ArmLinkClient`` (spec B, B14; main spec §8.3, §8.9; appendix protocol §3.8).

Built on the end of the pre-connected pipe the station handed down — ``from_handle(<int>)`` in the robot tier,
``from_connection(conn)`` for the station's own short-lived client. All radians are in follower joint order
``joint1..joint5, RL_joint``. Every request returns ``Result(ok, code, detail, sentence_de)``: ``code`` a stable
name from ``edubotics_boardproto.codes``, ``sentence_de`` its German sentence from ``texts_de`` with the parameters
the arm link sent (the newest STATE, the HELLO_ACK: the arm link knows what the sentence needs). A traj whose JUMP a
newer motion command overtook (``superseded``, §8.12) is ``ok`` with ``detail`` 1: no code, no sentence.

**Never blocks, never raises** (§8.9). ONE writer thread owns the send side (CPython's Windows
``PipeConnection`` refuses a second concurrent ``send_bytes``); no public method writes to the pipe on its caller's
thread. ``heartbeat()`` and ``setpoint()`` encode their frame and put it in a single-slot, latest-wins mailbox —
the condition's lock is held for the assignment only, never across I/O — and wake the writer, which sends, in
this order, the pending heartbeat, the pending setpoint, then the queued requests. A slot overwritten before it
was sent counts ``hb_coalesced`` / ``sp_coalesced``. ``True`` means handed to the writer, ``False`` the arm link is
gone; any internal error is counted and answered ``False``. A full pipe (the arm link stopped reading) keeps
``heartbeat()`` returning ``True`` at once with only the newest heartbeat waiting, so the board's watchdog latches
after 1.0 s — right, because an arm link that does not read does not relay either.

**The arm link gone** (EOF, a broken pipe, any error on send or receive): from then on ``heartbeat()`` and
``setpoint()`` answer ``False`` at once, every request ``armlink_gone`` without waiting, and ``on_link_state(
'absent', 'absent', 'armlink_gone')`` is called once (not after ``shutdown()``). The client never restarts the
process: a new process needs a new pipe pair and a new client.

**Requests** wait for their ``I_REPLY`` at most ``REQUEST_TIMEOUT_S`` (2.0 s; on timeout ``busy``), a PREPARE, which asks every
servo of the leader ten questions first, ``PREPARE_TIMEOUT_S``; they belong on
the engine's ordinary callback groups, never on the heartbeat's. Callbacks (``on_follower``, ``on_leader``,
``on_health``, ``on_event``, ``on_link_state``, ``on_teleop_state``, ``on_currents``) run on the client's reader thread and must
not block; an exception in one is logged and swallowed.

**The stops an order knows of.** ``FollowerSample.stops`` is the board's count of its own stops. Whoever judges a reading and
then asks for power, motion or a cleared latch hands in that reading's number as ``stops``: the board does none of it once
it has stopped or started since (``stopped_since``). Without one a request names the newest sample's, which is right for a
bench program that judges and asks in one thread, and for nobody else.

**The firmware update** (``firmware_update``, B10) is many requests, one after the other, on its caller's thread; heartbeats,
setpoints and stops go on beside it.

**Logic tests** (FX-E3) build the client with ``threads=False`` and a ``pump`` that runs their simulated world:
``pump_io`` then does the writer's and the reader's work on the caller's thread, and a request waits by pumping
on the injected clock.
"""

from __future__ import annotations

import collections
import logging
import math
import os
import threading
from typing import NamedTuple, Optional

from edubotics_boardproto import _generated as G
from edubotics_boardproto import arm_spec_gen as spec
from edubotics_boardproto import codes as _codes
from edubotics_boardproto import texts_de

from . import clock as _clock
from . import dfu, ipc
from . import rail as R

log = logging.getLogger("edubotics_armlink.client")

REQUEST_TIMEOUT_S = 2.0
CONNECT_TIMEOUT_S = 5.0
# Twice what the arm link can take over a PREPARE: 60 questions of 20 ms, half a second of patience, six asked once more, and
# 20 readings of at most 0.12 s (leader.py, leader_bus.py): 4.5 s. On a quiet PC it is 0.4.
PREPARE_TIMEOUT_S = 9.0
SUPERSEDED_DETAIL = 1
FW_ATTEMPTS = 3
FW_AGAIN = frozenset({"busy", "dfu_offset", "dfu_state", "dfu_sha_mismatch"})   # the link broke the transfer, not the image
_NS_PER_S = 1_000_000_000
_CODE_NAME = {c.value: c.name for c in _codes.CODES}
_CODE_NAME[_codes.RESULT_OK] = "ok"
_LINK_NAME = {number: name for name, number in G.ENUMS["link_state"].items()}
_TELEOP_NAME = {number: name for name, number in G.ENUMS["teleop_state"].items()}
_SOURCE_NAME = {number: name for name, number in G.ENUMS["event_source"].items()}
_SERVO_IDS = (1, 2, 3, 4, 5, 6)


class Result(NamedTuple):
    ok: bool
    code: str
    detail: int = 0
    sentence_de: str = ""


class TeleopPrep(NamedTuple):
    follower_q: Optional[list]
    leader_action_q: Optional[list]
    follower_age_s: Optional[float]
    leader_age_s: Optional[float]
    leader_ok: bool
    code: str
    leader_speed_rad_s: Optional[list]
    result: Result


class FollowerSample(NamedTuple):
    board_us: int
    arrival_mono_ns: int
    boot_id: int
    cycle: int
    kernel_state: int
    mode: int
    torque_mask: int
    latch_mask: int
    flags: int
    q_rad: tuple
    dq_rad_s: tuple
    load_frac: tuple
    goal_tick: tuple
    goal_rad: tuple
    status_bits: tuple
    missed_mask: int
    last_cmd_id: int
    queue_free: int
    stops: int


class LeaderSample(NamedTuple):
    request_mono_ns: int
    arrival_mono_ns: int
    seq: int
    ok_mask: int
    leader_tick: tuple
    action_rad: tuple          # the mapped leader reading before any clamp: the recorded action
    status_bits: tuple


class Health(NamedTuple):
    board_us: int
    arrival_mono_ns: int
    servos: tuple
    rx_bad_frames: int
    bus_corrupt: int
    bus_missed: int
    cycle_overruns: int
    max_cycle_us: int
    partial_samples: int
    ipc_dropped: int


class Currents(NamedTuple):
    """Register 69 of every servo in one cycle, with its sign, from a bench image alone (one step is 6.5 mA by the vendor); None: not
    read in that cycle. It may come behind a later FollowerSample: ``cycle`` says which one it belongs to."""
    board_us: int
    arrival_mono_ns: int
    cycle: int
    current: tuple


class Event(NamedTuple):
    board_us: int
    arrival_mono_ns: int
    code: str
    value: int
    source: str
    joint_mask: int
    cmd_id: int
    data: tuple
    sentence_de: str


class FirmwareInfo(NamedTuple):
    result: Result
    variant: Optional[int] = None
    fw_version: Optional[str] = None
    build_number: Optional[int] = None
    git_sha: Optional[bytes] = None
    chip_rev: Optional[int] = None
    mac: Optional[bytes] = None
    reset_reason: Optional[int] = None
    boot_count: Optional[int] = None
    boot_id: Optional[int] = None
    ota_state: Optional[int] = None
    kernel_state: Optional[int] = None
    probe_code: Optional[int] = None
    servos: Optional[tuple] = None
    features: Optional[int] = None


def sentence(code: str, params: Optional[dict] = None) -> str:
    """The German sentence of ``code`` with ``params`` ('' for ``ok`` and the codes never shown). Never raises."""
    if code == "ok":
        return ""
    params = dict(params or {})
    key = params.pop("sentence", code)
    for attempt in ((key, params), (code, {})):
        try:
            return texts_de.sentence(attempt[0], **attempt[1])
        except Exception:  # noqa: BLE001 - a sentence never breaks the caller
            continue
    return ""


def _ids(mask: int) -> list:
    return [sid for j, sid in enumerate(_SERVO_IDS) if mask & (1 << j)]


def event_sentence(code: str, joint_mask: int, data) -> str:
    """The sentence of an event, its parameters from the event's joint mask (best effort, never raises)."""
    joints = [j + 1 for j in range(6) if joint_mask & (1 << j)]
    params = {}
    if code == "collision":
        params = {"joints": ", ".join(str(j) for j in joints)}
    elif code in ("runaway_torque_off", "tracking_stop", "leader_out_of_range"):
        params = {"joint": joints[0] if joints else ""}
    elif code == "leader_fingerprint":                  # by event: servos of a leader that do not answer
        params = {"sentence": "leader_silent", "sid": spec.LEADER_SERVO_IDS[joints[0] - 1]} if joints else {}
    elif code in ("servo_torque_lost", "servo_torque_unexpected"):
        params = {"ids": _ids(joint_mask)}
    elif code == "bus_fault_latched":
        params = {"missing": _ids(joint_mask)}
    return sentence(code, params) if code in _codes.BY_NAME and _codes.BY_NAME[code].displayed else ""


def _six(values) -> list:
    out = [float(v) for v in values]
    if len(out) != 6:
        raise ValueError("six values, follower joint order")
    return out


class ArmLinkClient:
    """The engine-side API of the arm link (see the module docstring)."""

    def __init__(self, conn, *, clock=_clock.SYSTEM, threads: bool = True, pump=None, on_follower=None,
                 on_leader=None, on_health=None, on_event=None, on_link_state=None, on_teleop_state=None,
                 on_currents=None):
        self._conn = conn
        self._clock = clock
        self._threads = threads
        self._pump = pump
        self.on_follower = on_follower
        self.on_leader = on_leader
        self.on_health = on_health
        self.on_event = on_event
        self.on_link_state = on_link_state
        self.on_teleop_state = on_teleop_state
        self.on_currents = on_currents
        self._cond = threading.Condition()
        self._send_lock = threading.Lock()          # held by the writer across send_bytes, by nobody else
        self._hb: Optional[bytes] = None
        self._sp: Optional[bytes] = None
        self._queue = collections.deque()
        self._replies = {}
        self._abandoned = set()
        self._stops = 0                             # the newest sample's
        self._hello_ack = None
        self._next_req = 1
        self._hb_seq = 0
        self._sp_seq = 0
        self._gone = False
        self._closing = False
        self._stats = collections.Counter()
        self._threads_running = []
        if threads:
            for target, name in ((self._writer_loop, "armlink-client-writer"),
                                 (self._reader_loop, "armlink-client-reader")):
                thread = threading.Thread(target=target, name=name, daemon=True)
                thread.start()
                self._threads_running.append(thread)

    @classmethod
    def from_handle(cls, number: int, **kw) -> "ArmLinkClient":
        """The client on the end inherited as handle/fd ``number`` (main spec §8.2)."""
        return cls(ipc.connection_from_handle(number), **kw)

    @classmethod
    def from_connection(cls, conn, **kw) -> "ArmLinkClient":
        return cls(conn, **kw)

    # ── never blocking (§8.9) ──────────────────────────────────────────────
    def heartbeat(self, sensor_age_s: float = 0.0) -> bool:
        """The engine's liveness proof (main spec §8.5): handed to the writer (True) or the arm link is gone."""
        try:
            if self._gone:
                return False
            self._hb_seq = (self._hb_seq + 1) & 0xFFFFFFFF
            body = ipc.encode("I_HEARTBEAT", {"seq": self._hb_seq,
                                              "sensor_age_ms": min(max(int(sensor_age_s * 1000), 0), 0xFFFF)})
            with self._cond:
                if self._hb is not None:
                    self._stats["hb_coalesced"] += 1
                self._hb = body
                self._cond.notify()
            return True
        except Exception:  # noqa: BLE001 - nothing reaches the engine's timer callback
            self._stats["hb_errors"] += 1
            return False

    def setpoint(self, q_rad, v_ff=None, span_s=0) -> bool:
        """One row for mode ``setpoint`` (latest wins; a rest frame without a slope; main spec §8.3)."""
        try:
            if self._gone:
                return False
            q = _six(q_rad)
            if v_ff is None or not span_s:
                slope, span_us = [0.0] * 6, 0
            else:
                slope = _six(v_ff)
                span = float(span_s)
                span_us = 0 if not math.isfinite(span) or span <= 0 else min(int(round(span * 1e6)), 0xFFFFFFFF)
            self._sp_seq = (self._sp_seq + 1) & 0xFFFFFFFF
            body = ipc.encode("I_SETPOINT", {"seq": self._sp_seq, "q": q, "v_ff": slope, "span_us": span_us})
            with self._cond:
                if self._sp is not None:
                    self._stats["sp_coalesced"] += 1
                self._sp = body
                self._cond.notify()
            return True
        except Exception:  # noqa: BLE001
            self._stats["sp_errors"] += 1
            return False

    # ── the writer and the reader ──────────────────────────────────────────
    def _take_outgoing(self) -> list:
        """What the writer sends next, in order: the heartbeat, the setpoint, the queued requests (lock held)."""
        out = []
        if self._hb is not None:
            out.append(("hb", self._hb))
            self._hb = None
        if self._sp is not None:
            out.append(("sp", self._sp))
            self._sp = None
        while self._queue:
            out.append(("rq", self._queue.popleft()))
        return out

    def _send_all(self, items) -> None:
        with self._send_lock:
            for kind, body in items:
                try:
                    self._conn.send_bytes(body)
                except Exception as exc:  # noqa: BLE001 - any failure on send: the link is unusable
                    self._stats["send_errors"] += 1
                    self._mark_gone(exc)
                    return
                self._stats[{"hb": "hb_sent", "sp": "sp_sent", "rq": "requests_sent"}[kind]] += 1

    def _writer_loop(self) -> None:
        while True:
            with self._cond:
                while not (self._hb or self._sp or self._queue or self._gone or self._closing):
                    self._cond.wait()
                if self._gone or (self._closing and not (self._hb or self._sp or self._queue)):
                    return
                items = self._take_outgoing()
            self._send_all(items)

    def _reader_loop(self) -> None:
        while not self._gone:
            try:
                body = bytes(self._conn.recv_bytes())
            except Exception as exc:  # noqa: BLE001 - EOF, a broken pipe, a closed handle, a foreign failure
                self._mark_gone(exc)
                return
            self._dispatch(body)

    def pump_io(self, read: bool = True) -> None:
        """Without threads: the writer's work, then (``read``) every frame waiting (the logic tests' stepping)."""
        with self._cond:
            items = self._take_outgoing()
        if items:
            self._send_all(items)
        while read and not self._gone:
            try:
                if not self._conn.poll(0.0):
                    return
                body = self._conn.recv_bytes()
            except BlockingIOError:
                return
            except Exception as exc:  # noqa: BLE001
                self._mark_gone(exc)
                return
            self._dispatch(bytes(body))

    def _mark_gone(self, exc=None) -> None:
        with self._cond:
            if self._gone:
                return
            self._gone = True
            self._cond.notify_all()
            report = not self._closing
        if report:
            log.warning("the arm link is gone (%s)", type(exc).__name__ if exc else "closed")
            self._call(self.on_link_state, "absent", "absent", "armlink_gone")

    def _call(self, callback, *args) -> None:
        if callback is None:
            return
        try:
            callback(*args)
        except Exception:  # noqa: BLE001 - a callback never ends the reader
            log.exception("an arm-link callback raised")

    def _dispatch(self, body: bytes) -> None:
        try:
            self._dispatch_frame(body)
        except Exception:  # noqa: BLE001 - one frame never ends the reader
            self._stats["bad_frames"] += 1
            log.exception("an arm-link frame could not be handled")

    def _dispatch_frame(self, body: bytes) -> None:
        try:
            name, f = ipc.decode(body)
        except ValueError:
            self._stats["bad_frames"] += 1
            return
        if name == "I_REPLY":
            with self._cond:
                if f["req"] in self._abandoned:
                    self._abandoned.discard(f["req"])
                else:
                    self._replies[f["req"]] = (f["code"], f["detail"], bytes(f["op_payload"]))
                    self._cond.notify_all()
        elif name == "I_HELLO_ACK":
            with self._cond:
                self._hello_ack = f
                self._cond.notify_all()
        elif name == "I_FOLLOWER":
            self._stops = f["stops"]
            self._call(self.on_follower, FollowerSample(
                f["board_us"], f["arrival_mono_ns"], f["boot_id"], f["cycle"], f["kernel_state"], f["mode"],
                f["torque_mask"], f["latch_mask"], f["flags"], tuple(f["q"]), tuple(f["dq"]), tuple(f["load_frac"]),
                tuple(f["goal_tick"]), tuple(f["goal_q"]), tuple(f["status"]), f["missed_mask"], f["last_cmd_id"],
                f["queue_free"], f["stops"]))
        elif name == "I_LEADER":
            self._call(self.on_leader, LeaderSample(
                f["request_mono_ns"], f["arrival_mono_ns"], f["seq"], f["ok_mask"], tuple(f["leader_tick"]),
                tuple(f["action_q"]), tuple(f["status"])))
        elif name == "I_HEALTH":
            self._stats["partial_samples"] += f["partial_samples"]
            self._stats["ipc_dropped"] += f["ipc_dropped"]
            self._call(self.on_health, Health(
                f["board_us"], f["arrival_mono_ns"], tuple(f["servos"]), f["rx_bad_frames"], f["bus_corrupt"],
                f["bus_missed"], f["cycle_overruns"], f["max_cycle_us"], f["partial_samples"], f["ipc_dropped"]))
        elif name == "I_EVENT":
            code = _CODE_NAME.get(f["code"], str(f["code"]))
            self._call(self.on_event, Event(
                f["board_us"], f["arrival_mono_ns"], code, f["code"], _SOURCE_NAME.get(f["source"], str(f["source"])),
                f["joint_mask"], f["cmd_id"], tuple(f["data"]), event_sentence(code, f["joint_mask"], f["data"])))
        elif name == "I_CURRENTS":
            self._call(self.on_currents, Currents(
                f["board_us"], f["arrival_mono_ns"], f["cycle"],
                tuple(None if c == spec.CURRENT_UNREAD else c for c in f["current"])))
        elif name == "I_LINK_STATE":
            self._call(self.on_link_state, _LINK_NAME.get(f["follower"], str(f["follower"])),
                       _LINK_NAME.get(f["leader"], str(f["leader"])), _CODE_NAME.get(f["code"], str(f["code"])))
        elif name == "I_TELEOP_STATE":
            self._call(self.on_teleop_state, _TELEOP_NAME.get(f["state"], str(f["state"])),
                       _CODE_NAME.get(f["code"], str(f["code"])))
        else:
            self._stats["unexpected_frames"] += 1

    # ── requests ───────────────────────────────────────────────────────────
    def _wait(self, done, timeout_s: float) -> bool:
        deadline = self._clock.monotonic_ns() + int(timeout_s * _NS_PER_S)
        if self._threads:
            with self._cond:
                while not done():
                    left = (deadline - self._clock.monotonic_ns()) / _NS_PER_S
                    if left <= 0:
                        return False
                    self._cond.wait(left)
                return True
        while not done():
            if self._clock.monotonic_ns() >= deadline:
                return False
            if self._pump is not None:
                self._pump()
            else:
                self.pump_io()
        return True

    def _request(self, op: str, payload: bytes = b"", timeout_s: Optional[float] = None, unless=None):
        """``(code name, detail, op payload, sentence params)`` of one request (``REQUEST_TIMEOUT_S`` by default). ``unless()`` is asked
        in the very step that gives the request its place in the pipe, and a yes keeps it out."""
        timeout_s = REQUEST_TIMEOUT_S if timeout_s is None else timeout_s
        if self._gone:
            return "armlink_gone", 0, b"", {}
        with self._cond:
            if unless is not None and unless():
                return "ok", SUPERSEDED_DETAIL, b"", {}
            req = self._next_req
            self._next_req = self._next_req % 0xFFFFFFFF + 1
            self._queue.append(ipc.encode("I_REQUEST", {"req": req, "op": ipc.OPS[op], "op_payload": payload}))
            self._cond.notify()
        answered = self._wait(lambda: req in self._replies or self._gone, timeout_s)
        with self._cond:
            reply = self._replies.pop(req, None)
            if reply is None:
                if not answered and not self._gone:
                    self._abandoned.add(req)
                    self._stats["requests_timed_out"] += 1
        if reply is None:
            return ("armlink_gone" if self._gone else "busy"), 0, b"", {}
        code, detail, tail = reply
        return _CODE_NAME.get(code, str(code)), detail, tail, None

    def _result(self, op: str, payload: bytes = b"", fixed_size: int = 0, unless=None) -> Result:
        code, detail, tail, params = self._request(op, payload, unless=unless)
        if params is None:
            params = ipc.split_params(tail[fixed_size:])
        return Result(code == "ok", code, detail, sentence(code, params))

    def connect(self, timeout_s: float = CONNECT_TIMEOUT_S) -> Result:
        """The IPC handshake: ``ok``, ``ipc_version`` (another version, or a second client refused), ``busy``
        (no answer within ``timeout_s``) or ``armlink_gone``."""
        if self._gone:
            return Result(False, "armlink_gone", 0, sentence("armlink_gone"))
        with self._cond:
            self._hello_ack = None
            self._queue.append(ipc.encode("I_HELLO", {"ipc_version": ipc.IPC_VERSION,
                                                      "engine_pid": os.getpid() & 0xFFFFFFFF}))
            self._cond.notify()
        if not self._wait(lambda: self._hello_ack is not None or self._gone, timeout_s):
            return Result(False, "busy", 0, sentence("busy"))
        if self._gone:
            return Result(False, "armlink_gone", 0, sentence("armlink_gone"))
        if self._hello_ack["ipc_version"] != ipc.IPC_VERSION:
            return Result(False, "ipc_version", self._hello_ack["ipc_version"], sentence("ipc_version"))
        return Result(True, "ok")

    def _knew(self, stops: Optional[int]) -> int:
        return self._stops if stops is None else stops

    def energise(self, stops: Optional[int] = None, unless=None) -> Result:
        """``unless()``: somebody has let go of the arm since the caller looked. The board's ``stops`` do not tell of an „off“, and the arm link
        keeps a torque-on from landing behind one only when it was asked for before it: so the caller is asked here, in the step
        that gives the two their order. A yes is ``ok`` with ``SUPERSEDED_DETAIL``, and nothing was sent. It must not wait."""
        return self._result("energise", ipc.encode_op_fields("energise", {"stops": self._knew(stops)}), unless=unless)

    def torque_off(self, mask: int = 0x3F) -> Result:
        return self._result("torque_off", ipc.encode_op_fields("torque_off", {"value": mask}))

    def traj(self, joint_names, points, *, mode: str = "replace", purpose: str = "program",
             stops: Optional[int] = None, unless=None) -> Result:
        """A rail message (main spec §8.3, §8.6): ``points = [(t_s, positions), …]``; ``mode`` is ``replace``. ``unless()`` as for
        ``energise``: the caller has stopped this motion already. A stop overtakes only what was asked for before it."""
        if mode != "replace":
            raise ValueError("traj mode: only 'replace' (main spec §8.3, revision 9)")
        points = [(float(t), [float(v) for v in positions]) for t, positions in points]
        names = list(joint_names)
        if R.too_large(names, points) or len(names) > 255 or any(len(p) > 255 for _t, p in points):
            return Result(False, "traj_too_large", 0, sentence("traj_too_large"))
        payload = ipc.encode_traj(names, points, self._knew(stops), 0, G.ENUMS["traj_purpose"][purpose])
        return self._result("traj", payload, unless=unless)

    def mode(self, m: str, stops: Optional[int] = None) -> Result:
        """``hold`` stops the arm: the board asks it for no number."""
        return self._result("mode", ipc.encode_op_fields("mode", {"value": G.ENUMS["mode"][m], "stops": self._knew(stops)}))

    def stop(self, kind: str) -> Result:
        kinds = {"path": "path_decel", "hold": "hold_commanded", "hold_measured": "hold_measured"}
        return self._result("stop", ipc.encode_op_fields("stop", {"value": G.ENUMS["stop_kind"][kinds[kind]]}))

    def clear_latch(self, keys, stops: Optional[int] = None) -> Result:
        mask = 0
        for key in keys:
            mask |= 1 << G.BITS["latch"][key]
        return self._result("clear_latch", ipc.encode_op_fields("clear_latch", {"value": mask, "stops": self._knew(stops)}))

    def config_tighten(self, key: str, value) -> Result:
        if key == "collision_scope_add" and not isinstance(value, int):
            names = (value,) if isinstance(value, str) else tuple(value)
            value = 0
            for scope in names:
                value |= 1 << G.BITS["collision_scope"][scope]
        return self._result("config", ipc.encode_op_fields("config", {"key": G.ENUMS["config_key"][key],
                                                                       "value": int(value)}))

    def teleop_prepare(self) -> TeleopPrep:
        code, detail, tail, _params = self._request("teleop_prepare", timeout_s=PREPARE_TIMEOUT_S)
        try:
            follower_q, leader_q, f_age, l_age, leader_ok, speed, rest = ipc.decode_prepare(tail)
        except ipc.OpError:
            follower_q = leader_q = f_age = l_age = speed = None
            leader_ok, rest = False, b""
        result = Result(code == "ok", code, detail, sentence(code, ipc.split_params(rest)))
        return TeleopPrep(follower_q, leader_q, f_age, l_age, leader_ok, code, speed, result)

    def teleop_on(self, stops: Optional[int] = None) -> Result:
        return self._result("teleop_on", ipc.encode_op_fields("teleop_on", {"stops": self._knew(stops)}))

    def teleop_off(self) -> Result:
        return self._result("teleop_off")

    def firmware_info(self) -> FirmwareInfo:
        code, detail, tail, _params = self._request("fw_info")
        result = Result(code == "ok", code, detail, sentence(code))
        if code != "ok":
            return FirmwareInfo(result)
        try:
            ack, _rest = ipc.decode_hello_ack(tail)
        except ValueError:
            return FirmwareInfo(Result(False, "bad_length", 0, sentence("bad_length")))
        return FirmwareInfo(result, ack["variant"], ack["fw_version"], ack["build_number"], bytes(ack["git_sha"]),
                            ack["chip_rev"], bytes(ack["mac"]), ack["reset_reason"], ack["boot_count"], ack["boot_id"],
                            ack["ota_state"], ack["kernel_state"], ack["probe_code"], tuple(ack["servos"]),
                            ack["features"])

    def firmware_update(self, image: bytes, sha256: bytes, build_number: int, progress_cb=None) -> Result:
        """The signed ``image`` onto the board, up to its confirmed first start; blocks for about a minute
        (``dfu.fw_update_timeout_s`` is the bound). ``ok`` at once when this build runs already. ``progress_cb(bytes the
        board has, all)`` after every sector. Every step has ``dfu.STEP_TIMEOUT_S`` of its own; a transfer the link broke
        is begun again, ``FW_ATTEMPTS`` in all."""
        for attempt in range(1, FW_ATTEMPTS + 1):
            result = self._firmware_update(bytes(image), sha256, build_number, progress_cb)
            if result.code not in FW_AGAIN or self._gone:
                break
            log.warning("firmware update to build %d: %s (attempt %d of %d)", build_number, result.code, attempt, FW_ATTEMPTS)
        return result

    def _firmware_update(self, image, sha256, build_number, progress_cb) -> Result:
        def step(op, payload=b""):
            code, detail, tail, params = self._request(op, payload, dfu.STEP_TIMEOUT_S)
            return Result(code == "ok", code, detail, sentence(code, ipc.split_params(tail) if params is None else params))
        got = step("fw_update_begin", ipc.encode_fw_begin(len(image), sha256, build_number))
        if not got.ok or got.detail:
            return got
        for at in range(0, len(image), ipc.FW_PIECE):
            piece = image[at:at + ipc.FW_PIECE]
            got = step("fw_update_data", ipc.encode_fw_data(at, piece))
            if not got.ok:
                return got
            if progress_cb is not None:
                self._call(progress_cb, at + len(piece), len(image))
        for op in ("fw_update_end", "fw_update_confirm"):
            got = step(op)
            if not got.ok:
                return got
        return Result(True, "ok")

    def read_state_ring(self) -> list:
        """The board's last 10 s of compact state ([] when it could not be read; the reason is logged)."""
        code, _detail, tail, _params = self._request("read_state_ring")
        if code != "ok":
            log.warning("read_state_ring: %s", code)
            return []
        try:
            items, _rest = ipc.decode_ring(tail)
        except ipc.OpError:
            return []
        return items

    def shutdown(self) -> Result:
        """Teleop off, ports closed, no torque change; the arm link then exits 0 (no ``armlink_gone``)."""
        with self._cond:
            self._closing = True
        return self._result("shutdown")

    def stats(self) -> dict:
        with self._cond:
            return dict(self._stats)

    @property
    def gone(self) -> bool:
        return self._gone

    def close(self) -> None:
        """Close this end (the arm link sees EOF; its board latches by mode within 1.0 s)."""
        with self._cond:
            self._closing = True
            self._cond.notify_all()
        try:
            self._conn.close()
        except OSError:
            pass
