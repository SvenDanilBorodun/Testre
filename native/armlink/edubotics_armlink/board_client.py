# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The board client: the arm link's session with the HAT (A) firmware (spec B, B13a; appendix protocol §2,
§3.1–§3.4).

**Connecting.** PROBE, repeated every 150 ms until PROBE_ACK; the version choice — the highest protocol
both the app (N and N−1) and the firmware speak; none in common is ``app_too_old`` / ``firmware_too_old``
and nothing more is sent; then HELLO with a fresh random nonce. A refused HELLO_ACK ends with its refuse
code; an accepted one whose ``schema_hash`` is not this build's for that version ends with
``schema_mismatch`` and the client uses no session (FX-A8). An accepted arm-link session is not ready yet:
the board then sends ARM_SPEC, the hash of the arm spec it was built with (owner decision D6), and only this
build's hash (``arm_spec_gen.arm_spec_matches``) lets the session go on. A RECEIVED ARM_SPEC with another hash
ends the connect with ``schema_mismatch`` at once, in a running session too. A MISSING one — a STATE or HEALTH
before it, or none within ``HELLO_REPLY_S`` — is most likely its frame lost on the link (the board sends it in
the same breath as HELLO_ACK), so the client PROBEs and HELLOs again, as for a missing HELLO_ACK; events
received meanwhile stay held. ``ARM_SPEC_MISSES`` misses in a row (counted from each connect; every HELLO
after a session that proved its arm spec starts a new one) end it with ``arm_spec_missing`` (review AL-R2,
decision O5): a code of its own, because the support sentence of ``schema_mismatch`` would be false for a board
of this very build. A refused board's events are dropped, nothing is forwarded and nothing more is sent, so no
motion is possible. An update-only session (``host_kind`` 4 at the firmware's ``proto_max``) is always possible
and exempt from both hashes (FX-A2).

**Commands.** ``cmd_id`` from one counter for the client's life (never 0; it wraps after 2³²−1). How long an answer is waited
for comes from ``bp_schema`` (``ack``): a command is sent again after its deadline, each next wait is twice the last, and it is given
up at the end of its patience; for all that only touch the board's memory that is the board's own second. A re-send repeats the same
``cmd_id`` and an ACK matches its ``cmd_id``, whichever send it answers. One that is given up reports ``busy`` and drops the
session: the link goes ``connecting`` and PROBE + HELLO run again. A command not answered before a new HELLO
is reported ``busy`` and never sent in the new session (FX-C14), and nothing of it is resumed: a rail message
with a frame in flight at a reconnect ends there (one STOP, decision 20), because the board's STATE
``last_cmd_id`` is set for every answered command, refused ones included, and cannot tell an applied frame from
a refused one. Commands leave in the order they were submitted, from a queue: a command goes out only while
fewer than ``CMD_WINDOW`` ids lie between it and the oldest one still unanswered (review FW-1: a re-send is
safe only while the board remembers its id; the board keeps the last 32 and never evicts a queued one, and 8
stays inside even the 16 of a board from before that fix); a TRAJ, and a MODE into teleop or setpoint, wait
until the session's first HEARTBEAT has gone out (the board refuses them ``link_stale`` before it, review AL-2).
Such a held command is answered ``link_stale`` once it has waited ``MOTION_HOLD_S``, and ``busy`` when any other
command is submitted behind it before then (nothing overtakes it, and a stop must not be followed by it).

**The priority lane** (review AL-R5, decision 21). STOP, TORQUE_OFF and MODE ``HOLD`` (how the engine stops
TELEOP and SETPOINT) never wait behind the window: such a command answers every command queued before it and
not yet written ``busy`` — it is the latest intent, so nothing submitted before it reaches the board after it
(a TORQUE_OFF never overtakes an earlier ENERGISE, a STOP is never followed by an earlier TRAJ) — and is
written at once, unless one of its kind is still unanswered (then it queues like any command). So at most
``CMD_WINDOW`` + 3 = 11 ids are unanswered, below the board's 16-command queue and inside its 32-id memory. The
promise holds for re-sends too (review AL-R7): once a priority command is written, every older command still
unanswered — but another STOP, TORQUE_OFF or MODE HOLD, which only stops as well — is fenced: it is never sent
again, and ends ``busy`` (its fate unknown) at its deadline unless its ACK arrives first, so a lost ENERGISE
never lands after the TORQUE_OFF. (A TRAJ is answered at once, by the motion epoch.)

**Motion epochs** (review AL-R6, AL-R8; the one arbitration point for every producer of motion). Every MODE,
STOP, TORQUE_OFF and TRAJ JUMP (``opens_motion_epoch``), from any caller, opens a new epoch at its submit, under
the client's lock; its ``Pending.epoch`` names it, and every other command carries the epoch it was submitted in.
Opening one answers every TRAJ of an older epoch still unanswered ``superseded`` — never written or never sent
again, its late answer ignored — and a command submitted with ``epoch=`` an epoch no longer current is answered
``superseded`` at once and never written (no ``cmd_id``): the rail's APPENDs ride on their message's epoch, its
owed STOP on the epoch it was decided in. ``motion_taken_over(epoch)``: True once a later STOP, TORQUE_OFF or
MODE HOLD was submitted (each stops the board itself) or a later MODE or JUMP was answered ``ok``; None while such
a later MODE or JUMP is unanswered; False when every later one was refused or lost, or there is none.

**The stops an order knows of** (``bp_schema.stops``). ENERGISE, TRAJ, MODE and CLEAR_LATCH name the board's count of its
own stops as their asker had read it, and the board does none of them once it has another: ``stopped_since``. The arm link
hands in the number of the engine, which judged the reading; a command submitted without one (the bench programs, which
judge what this client delivers) gets the newest STATE's, 0 before the first.

**Every new session** — after a board reset, a command given up or any other re-HELLO, and the client's first —
first re-applies the client's CONFIG (per key the tightest value a CONFIG was accepted with; the collision
scope as the union of every accepted scope; FX-E8) before anything is forwarded: samples received meanwhile are
dropped and counted, events wait and follow in order, requests are refused ``busy``. A ``boot_id`` the client
has not seen before — its first session's included (review AL-12) — delivers EVENT ``boot`` before the first
sample of that epoch (FX-A6): the board's own (``board_us`` > 0), or, when none came (its frame lost, or the
board's boot was announced to an earlier session), one made from HELLO_ACK (``board_us`` 0). An arm-link
session in which nothing arrives for ``SILENCE_S`` while no flash command is pending counts as lost, as does an
ERROR ``session``: ``SILENCE_S`` lies above the board's own link watchdog (``T_LINK``, which CONFIG can only
shorten), so a host read stall the board survives never ends the session (review AL-2), and a board that
restarted while nothing was sent to it is still found.

**Time.** A frame's ``arrival_mono_ns`` is the transport's stamp of the read that completed it, taken
before anything is decoded; every timer reads the injected clock (FX-E3). **Board LOG** text keeps only
printable ASCII: every other byte becomes ``?`` before it reaches the log (FX-G3).

**Threads.** ``start()`` runs the transport's reader thread, which feeds the client; without it (tests and
one-thread tools), the one thread that drives the client pumps the transport, also inside the waiting calls.
Callbacks (``on_state``, ``on_health``, ``on_event``, ``on_link_state``, ``on_currents``) run on that feeding thread only —
the reader thread with ``start()`` — outside the client's lock, one at a time and in order; the one exception
is ``close()``, which delivers the last ones on its caller's thread after the reader has stopped. A callback
must not block; it may ``submit`` and ``heartbeat`` (they never wait), and a call that waits for the board
(``connect``, ``command``, ``config_tighten``, ``pump``) raises ``RuntimeError`` inside a callback (review
AL-4). Every frame to the board leaves through one method under one write lock: one writer at a time.
"""

from __future__ import annotations

import collections
import logging
import secrets
import threading
from typing import NamedTuple, Optional

from edubotics_boardproto import _generated as G
from edubotics_boardproto import arm_spec_gen as _spec
from edubotics_boardproto import codes as _codes
from edubotics_boardproto import NAMES_STOPS, frame, pack, unpack

from . import clock as _clock
from .transport import LINK_BAUD

BP_PROTOCOL_VERSION = G.BP_PROTOCOL_VERSION
PROBE_RETRY_S = 0.15            # a PROBE_ACK comes within 150 ms (appendix protocol §4.2)
HELLO_REPLY_S = 0.15            # a HELLO_ACK too; else PROBE again
T_LINK_S = _spec.T_LINK_US / 1_000_000       # the board's link watchdog (CONFIG only shortens it)
SILENCE_S = T_LINK_S + 0.5      # an arm-link session with no frame for this long is gone (STATE is 100 Hz)
MOTION_HOLD_S = T_LINK_S        # a motion command waits this long for the session's first heartbeat
CMD_WINDOW = 8                  # ids from the oldest unanswered command to the newest sent (review FW-1);
                                # the priority lane adds at most one STOP, TORQUE_OFF and MODE HOLD each
CONNECT_TIMEOUT_S = 2.0
ARM_SPEC_MISSES = 3             # arm-link HELLOs in a row without ARM_SPEC before the link is refused (O5)
ARM_SPEC_MISSING = "arm_spec_missing"   # that refusal's code (bp_schema 74)

_NS_PER_S = 1_000_000_000
_NS_PER_MS = 1_000_000

log = logging.getLogger("edubotics_armlink.board")

_CODE_NAME = {c.value: c.name for c in _codes.CODES}
_CODE_NAME[_codes.RESULT_OK] = "ok"
_LOG_LEVELS = {1: logging.INFO, 2: logging.WARNING}
_NOT_PRINTABLE = {i: "?" for i in range(0x100) if not 0x20 <= i <= 0x7E}
_SCOPE_BITS = G.BITS["collision_scope"]
_MOTION_MODES = (G.MODE_TELEOP, G.MODE_SETPOINT, G.MODE_TELEOP_ONBOARD)
_CONFIG_KEYS = G.ENUMS["config_key"]
_FINAL = ("ready", "refused", "failed", "closed")
_TRAJ_APPEND = 1 << G.TRAJ_FLAGS_BIT_APPEND


def code_name(value: int) -> str:
    return _CODE_NAME.get(value, str(value))


def sanitise_log_text(text: str) -> str:
    """Board LOG text as one printable line: every character outside 0x20–0x7E becomes ``?``."""
    return text.translate(_NOT_PRINTABLE)


def _needs_heartbeat(pending) -> bool:
    """The commands the board refuses ``link_stale`` before a heartbeat of the session (appendix protocol §2)."""
    return pending.name == "TRAJ" or (pending.name == "MODE" and pending.fields.get("mode") in _MOTION_MODES)


def opens_motion_epoch(name: str, fields) -> bool:
    """Whether the command opens a new motion epoch: any MODE, STOP or TORQUE_OFF, and a TRAJ JUMP."""
    if name in ("MODE", "STOP", "TORQUE_OFF"):
        return True
    return name == "TRAJ" and not (fields or {}).get("flags", 0) & _TRAJ_APPEND


def priority_kind(name: str, fields) -> Optional[str]:
    """``STOP``, ``TORQUE_OFF`` or ``MODE_HOLD`` for a command that takes the priority lane, else None."""
    if name in ("STOP", "TORQUE_OFF"):
        return name
    if name == "MODE" and (fields or {}).get("mode") == G.MODE_HOLD:
        return "MODE_HOLD"
    return None


def choose_protocol(app: int, fw_min: int, fw_max: int):
    """``(version, None)``: the highest version an app of protocol ``app`` (which also speaks ``app − 1``,
    never below 1) and a firmware of ``fw_min..fw_max`` share; else ``(None, refusal code)``."""
    low = max(max(1, app - 1), fw_min)
    high = min(app, fw_max)
    if low <= high:
        return high, None
    return None, "app_too_old" if fw_min > app else "firmware_too_old"


class Received(NamedTuple):
    """A STATE, HEALTH, EVENT or DIAG_CURRENTS the board sent, with the arm link's stamp and the session's ``boot_id``."""
    name: str
    fields: dict
    arrival_mono_ns: int
    boot_id: int


class Result(NamedTuple):
    """The answer to a command: ``code`` ``"ok"`` or a code name, the ACK's ``detail``, and the other frames
    that carried its ``cmd_id`` before the ACK (a PROV_CHALLENGE_ACK, DIAG_STATE_RING_ITEMs, …)."""
    code: str
    detail: int = 0
    replies: tuple = ()

    @property
    def ok(self) -> bool:
        return self.code == "ok"


class ConnectResult(NamedTuple):
    code: str
    probe_ack: Optional[dict] = None
    hello_ack: Optional[dict] = None


class Session(NamedTuple):
    proto: int
    host_kind: int
    nonce: int
    boot_id: int
    update_only: bool
    hello_ack: dict


class Pending:
    """One command on its way: its result is set exactly once."""

    __slots__ = ("name", "fields", "cmd_id", "wait_ns", "patience_ns", "deadline_ns", "give_up_ns", "flash", "config",
                 "replies", "result", "epoch", "fenced")

    def __init__(self, name, fields, cmd_id, rule=None, config=None):
        self.name = name
        self.fields = fields
        self.cmd_id = cmd_id
        self.wait_ns = 0 if rule is None else G.ack_deadline_ms(name, fields) * _NS_PER_MS       # … until it is sent again
        self.patience_ns = 0 if rule is None else rule["patience"] * self.wait_ns                # … until it is given up
        self.deadline_ns = self.give_up_ns = 0
        self.flash = rule is not None and rule["class"] == "flash"
        self.config = config
        self.replies = []
        self.result = None
        self.epoch = 0                    # the motion epoch it was submitted in (or opened)
        self.fenced = False               # written before a priority command: never sent again

    @property
    def done(self) -> bool:
        return self.result is not None


class BoardClient:
    """The session with one board over one transport (spec B, B13a)."""

    def __init__(self, transport, *, clock=_clock.SYSTEM, protocol=BP_PROTOCOL_VERSION,
                 host_kind=G.HOST_KIND_ARMLINK, schema_hashes=None, on_state=None, on_health=None,
                 on_event=None, on_link_state=None, on_currents=None):
        self._transport = transport
        self._clock = clock
        self._protocol = protocol
        self._host_kind = host_kind
        self._hashes = dict(G.SCHEMA_HASHES if schema_hashes is None else schema_hashes)
        self._callbacks = {"STATE": on_state, "HEALTH": on_health, "EVENT": on_event, "DIAG_CURRENTS": on_currents}
        self._on_link_state = on_link_state
        self._lock = threading.Lock()
        self._cond = threading.Condition(self._lock)
        self._write_lock = threading.Lock()
        self._delivering_on = None      # the thread running callbacks right now
        self._out = []
        self._decoder = frame.StreamDecoder()
        self._reader = False
        self._phase = "idle"            # idle, probing, hello, arm_spec, reapplying, ready, refused, failed, closed
        self._update_only = False
        self._timer_ns = None           # probing: the next PROBE; hello: give the HELLO up; arm_spec: refuse
        self._hello_nonce = 0
        self._hello_proto = 0
        self._probe_ack = None
        self._hello_ack = None
        self._refusal = None
        self.session: Optional[Session] = None
        self.link_state = "absent"
        self._link = None
        self._boot_id = None
        self._stops = 0                     # the newest STATE's
        self._boot_due = False
        self._held_events = []
        self._arm_spec_misses = 0           # arm-link HELLO_ACKs in a row with no ARM_SPEC after them
        self._reapply = set()
        self._config = {}
        self._unsent = collections.deque()   # submitted, not sent yet, in order
        self._pending = {}                  # sent, unanswered, in send order
        self._hb_sent = False               # a HEARTBEAT of this session went out
        self._motion_epoch = 0              # the current motion epoch (see the module docstring)
        self._epoch_stopped = 0             # the newest epoch a STOP, TORQUE_OFF or MODE HOLD opened
        self._epoch_taken = 0               # the newest epoch a MODE or JUMP opened that the board answered ok
        self._epoch_open = {}               # epoch → the MODE or JUMP that opened it, while undecided
        self._held_since_ns = None          # since when the queue's head waits for that heartbeat
        self._next_cmd_id = 1
        self._seq = 0
        self._flushed = False
        self._last_rx_ns = 0
        self._stats = dict.fromkeys(("bad_frames", "bad_messages", "stale_acks", "stale_hello_acks", "resends",
                                     "busy", "motion_unsent", "samples_dropped", "heartbeats_dropped", "sessions",
                                     "boot_made", "config_refused", "arm_spec_missed", "superseded",
                                     "setpoints_dropped"), 0)

    # ── public ─────────────────────────────────────────────────────────────
    def start(self) -> None:
        """Read the transport on its own thread from now on."""
        self._reader = True
        self._transport.start_reader(self._fed, self._on_transport_error)

    def connect(self, update_only: bool = False, timeout_s: float = CONNECT_TIMEOUT_S) -> ConnectResult:
        """A new session (any running one ends first); ``update_only``: ``host_kind`` 4 at the firmware's
        ``proto_max``. ``no_board`` when nothing answered within ``timeout_s``."""
        self._refuse_inside_callback("connect")
        with self._lock:
            if self._phase == "closed":
                return ConnectResult("no_board")
            self._update_only = update_only
            self._probe_ack = self._hello_ack = self._refusal = None
            self._transport.set_baudrate(LINK_BAUD)
            self._start_connect("ok")
        deadline = self._clock.monotonic_ns() + int(timeout_s * _NS_PER_S)
        self._wait_for(lambda: self._phase in _FINAL, deadline)
        with self._lock:
            if self._phase == "ready":
                result = ConnectResult("ok", self._probe_ack, self._hello_ack)
            elif self._phase in _FINAL:
                result = ConnectResult(self._refusal or "no_board", self._probe_ack, self._hello_ack)
            else:
                self._phase = "idle"
                self._timer_ns = None
                self._set_link("absent", "no_board")
                result = ConnectResult("no_board", self._probe_ack, self._hello_ack)
        self._deliver_unless_threaded()
        return result

    def submit(self, name: str, fields: Optional[dict] = None, *, epoch: Optional[int] = None) -> Pending:
        """Queue command ``name`` (its ``cmd_id`` is allocated here) and send what the window and the
        heartbeat rule allow; never waits. Without a ready session it is answered ``busy`` at once. With
        ``epoch``: only while that motion epoch is still the current one, else answered ``superseded``."""
        with self._lock:
            if self._phase != "ready":
                pending = self._refused_now(name, fields)
            elif epoch is not None and epoch != self._motion_epoch:
                pending = Pending(name, dict(fields or {}), 0)
                pending.epoch = epoch
                pending.result = Result("superseded")
                self._stats["superseded"] += 1
            else:
                pending = self._enqueue(name, dict(fields or {}))
        self._deliver_unless_threaded()
        return pending

    @property
    def motion_epoch(self) -> int:
        """The current motion epoch."""
        return self._motion_epoch

    def motion_taken_over(self, epoch: int) -> Optional[bool]:
        """Whether a motion command after ``epoch`` took the board over (see the module docstring): True, False,
        or None while a later MODE or JUMP is still unanswered."""
        with self._lock:
            self._settle_epochs()
            if self._epoch_stopped > epoch or self._epoch_taken > epoch:
                return True
            if any(opened > epoch for opened in self._epoch_open):
                return None
            return False

    def command(self, name: str, fields: Optional[dict] = None) -> Result:
        """``submit`` and wait for the answer (an ACK, or ``busy`` once it is given up)."""
        self._refuse_inside_callback("command")
        pending = self.submit(name, fields)
        self._wait_for(lambda: pending.done)
        return pending.result

    def config_tighten(self, key: str, value) -> Result:
        """CONFIG ``key`` (a ``config_key`` name) = ``value``; ``collision_scope_add`` also takes scope names.
        Accepted values are remembered and re-applied in every new session (FX-E8)."""
        self._refuse_inside_callback("config_tighten")
        key_id = _CONFIG_KEYS[key]
        if key == "collision_scope_add" and not isinstance(value, int):
            names = (value,) if isinstance(value, str) else tuple(value)
            value = 0
            for scope in names:
                value |= 1 << _SCOPE_BITS[scope]
        with self._lock:
            if self._phase != "ready":
                pending = self._refused_now("CONFIG", {})
            else:
                pending = self._enqueue("CONFIG", {"key": key_id, "value": value}, config=(key_id, value))
        self._deliver_unless_threaded()
        self._wait_for(lambda: pending.done)
        return pending.result

    def heartbeat(self) -> bool:
        """One board HEARTBEAT of this session; ``False`` when there is no session to send it in."""
        with self._lock:
            if self.session is None or self._phase not in ("reapplying", "ready"):
                self._stats["heartbeats_dropped"] += 1
                return False
            sent = self._send("HEARTBEAT", {"session_nonce": self.session.nonce})
            if sent:
                self._hb_sent = True
                self._send_queued(self._clock.monotonic_ns())
        self._deliver_unless_threaded()
        return sent

    def setpoint(self, fields: dict) -> bool:
        """One SETPOINT of this session (appendix protocol §3.2: no ACK, the board takes the newest per cycle);
        ``False`` (counted ``setpoints_dropped``) without a ready session. Never waits for the board (B14)."""
        with self._lock:
            if self._phase != "ready" or self.session is None:
                self._stats["setpoints_dropped"] += 1
                return False
            sent = self._send("SETPOINT", fields)
        self._deliver_unless_threaded()
        return sent

    def wait(self, pending: Pending, timeout_s: Optional[float] = None) -> bool:
        """Until ``pending`` is answered (``True``) or ``timeout_s`` passed on the injected clock (``False``);
        refused inside a callback like every call that waits for the board."""
        self._refuse_inside_callback("wait")
        deadline = None if timeout_s is None else self._clock.monotonic_ns() + int(timeout_s * _NS_PER_S)
        return self._wait_for(lambda: pending.done, deadline)

    @property
    def failed(self) -> bool:
        """The port raised (a cable pulled, a write blocked past ``WRITE_TIMEOUT_S``): terminal for this client
        (spec B §8.12 (e), O3); the arm link's supervisor runs discovery again."""
        return self._phase == "failed"

    def release_port(self) -> None:
        """Let go of the port of a failed client, which stays ``failed``: a serial port belongs to one opener at a time,
        so whoever searches for the board again would find this client's dead handle in the way."""
        try:
            self._transport.close()
        except OSError as exc:
            log.warning("the failed port did not close: %s", exc)

    def pump(self) -> None:
        """One read of the transport (at most its read timeout) and everything it completes."""
        self._refuse_inside_callback("pump")
        try:
            data, arrival_ns = self._transport.read_chunk()
        except OSError as exc:
            self._on_transport_error(exc)
            return
        self._fed(data, arrival_ns)

    def _fed(self, data: bytes, arrival_ns: int) -> None:
        self.feed(data, arrival_ns, self._transport.asked_ns)

    def feed(self, data: bytes, arrival_ns: int, asked_ns: Optional[int] = None) -> None:
        """Bytes from the board read at ``arrival_ns`` (empty: the read timed out); then the timers, which are judged as of
        ``asked_ns``, when that read began: what came later may lie in the port unread."""
        with self._lock:
            if self._phase == "closed":
                return
            if data:
                for event in self._decoder.feed_events(data):
                    if event.kind != "frame":
                        self._stats["bad_frames"] += 1
                        continue
                    try:
                        name, fields = unpack(event.packet)
                    except G.MessageError:
                        self._stats["bad_messages"] += 1
                        continue
                    self._last_rx_ns = arrival_ns
                    self._on_frame(name, fields, arrival_ns)
            self._tick(arrival_ns if asked_ns is None else asked_ns)
            if self._phase in ("reapplying", "ready"):
                self._send_queued(self._clock.monotonic_ns())
            self._cond.notify_all()
        self._deliver()

    def stats(self) -> dict:
        with self._lock:
            return dict(self._stats)

    def pulse(self) -> None:
        """The board's RESET key (``Transport.en_pulse``): for a firmware that answers nothing. The session is gone with it."""
        with self._lock:
            self._drop_session()
        try:
            self._transport.en_pulse()
        except OSError as exc:
            self._on_transport_error(exc)

    def close(self) -> None:
        """End the session's use: every pending command ``busy``, the reader stopped, the port closed."""
        with self._lock:
            self._drop_session()
            self._phase = "closed"
            self._timer_ns = None
            self._set_link("absent", "ok")
            self._cond.notify_all()
        self._transport.close()
        self._deliver()                 # the reader has stopped: the last callbacks run on this thread

    # ── connecting ─────────────────────────────────────────────────────────
    def _start_connect(self, cause: str) -> None:
        self._drop_session()
        self._arm_spec_misses = 0
        self._phase = "probing"
        self._set_link("connecting", cause)
        if self._send("PROBE", {}):
            self._timer_ns = self._clock.monotonic_ns() + int(PROBE_RETRY_S * _NS_PER_S)

    def _on_probe_ack(self, fields: dict) -> None:
        if self._phase != "probing":
            return
        self._probe_ack = fields
        if self._update_only:
            proto = fields["proto_max"]
        else:
            proto, refusal = choose_protocol(self._protocol, fields["proto_min"], fields["proto_max"])
            if refusal is not None:
                self._refuse(refusal)
                return
        nonce = 0
        while nonce == 0:
            nonce = secrets.randbits(32)
        self._hello_nonce = nonce
        self._hello_proto = proto
        self._phase = "hello"
        kind = G.HOST_KIND_UPDATE_ONLY if self._update_only else self._host_kind
        if self._send("HELLO", {"proto": proto, "host_kind": kind, "session_nonce": nonce}):
            self._timer_ns = self._clock.monotonic_ns() + int(HELLO_REPLY_S * _NS_PER_S)

    def _on_hello_ack(self, fields: dict, arrival_ns: int) -> None:
        if self._phase != "hello" or fields["session_nonce"] != self._hello_nonce:
            self._stats["stale_hello_acks"] += 1
            return
        self._hello_ack = fields
        if not fields["proto_accepted"]:
            self._refuse(code_name(fields["refuse_code"]))
            return
        if fields["proto_accepted"] != self._hello_proto:
            self._refuse("session")
            return
        if not self._update_only and self._hashes.get(self._hello_proto) != bytes(fields["schema_hash"]):
            self._refuse("schema_mismatch")
            return
        if fields["boot_id"] != self._boot_id:      # the client's first session too (review AL-12)
            self._boot_due = True
        self._boot_id = fields["boot_id"]
        kind = G.HOST_KIND_UPDATE_ONLY if self._update_only else self._host_kind
        self.session = Session(self._hello_proto, kind, self._hello_nonce, fields["boot_id"], self._update_only,
                               fields)
        self._stats["sessions"] += 1
        self._last_rx_ns = arrival_ns
        if self._update_only:
            self._start_reapply()
        else:                                       # the board's ARM_SPEC comes next (D6)
            self._phase = "arm_spec"
            self._timer_ns = self._clock.monotonic_ns() + int(HELLO_REPLY_S * _NS_PER_S)

    def _on_arm_spec(self, fields: dict) -> None:
        if self._update_only or self._phase not in ("arm_spec", "reapplying", "ready"):
            return
        if not _spec.arm_spec_matches(fields["arm_spec_hash"]):
            log.error("the board was built from another arm spec (%s); refused", bytes(fields["arm_spec_hash"]).hex())
            self._refuse("schema_mismatch")
        elif self._phase == "arm_spec":
            self._start_reapply()

    def _arm_spec_missing(self, why: str) -> None:
        """No ARM_SPEC after an accepted arm-link HELLO_ACK: PROBE and HELLO again (the held events stay
        held); ``ARM_SPEC_MISSES`` in a row refuse the link ``arm_spec_missing``."""
        self._arm_spec_misses += 1
        self._stats["arm_spec_missed"] += 1
        if self._arm_spec_misses >= ARM_SPEC_MISSES:
            log.error("the board sent no ARM_SPEC after %d HELLO_ACKs in a row (last: %s); refused",
                      self._arm_spec_misses, why)
            self._refuse(ARM_SPEC_MISSING)
            return
        log.warning("no ARM_SPEC after the HELLO_ACK (%s); PROBE again", why)
        self.session = None
        self._phase = "probing"
        if self._send("PROBE", {}):
            self._timer_ns = self._clock.monotonic_ns() + int(PROBE_RETRY_S * _NS_PER_S)

    def _start_reapply(self) -> None:
        self._timer_ns = None
        self._phase = "reapplying"
        if not self._update_only:
            for key_id, value in self._config.items():
                pending = self._enqueue("CONFIG", {"key": key_id, "value": value})
                if self._phase != "reapplying":   # the port failed
                    return
                self._reapply.add(pending.cmd_id)
        if not self._reapply:
            self._become_ready()

    def _become_ready(self) -> None:
        self._phase = "ready"
        self._set_link("ok", "ok")
        held, self._held_events = self._held_events, []
        for received in held:
            self._deliver_event(received)

    def _refuse(self, code: str) -> None:
        self._drop_session(deliver_held=False)      # a refused board's events are never forwarded
        self._phase = "refused"
        self._refusal = code
        self._timer_ns = None
        self._set_link("lost", code)

    def _lose_session(self, cause: str) -> None:
        log.warning("board session lost (%s); connecting again", cause)
        self._start_connect(cause)

    def _drop_session(self, deliver_held: bool = True) -> None:
        """Every command of the session ends ``busy``, sent or still queued; events held for the session are
        delivered (``deliver_held``) or dropped."""
        pending, self._pending = self._pending, {}
        queued, self._unsent = list(self._unsent), collections.deque()
        self._reapply = set()
        self._hb_sent = False
        self._held_since_ns = None
        for p in list(pending.values()) + queued:
            p.result = Result("busy", 0, tuple(p.replies))
            self._stats["busy"] += 1
        self.session = None
        held, self._held_events = self._held_events, []
        for received in held if deliver_held else ():
            self._deliver_event(received)

    # ── commands ───────────────────────────────────────────────────────────
    def _refused_now(self, name: str, fields) -> Pending:
        if name not in G.ACK_RULES:
            raise ValueError(f"{name} is not a command")
        pending = Pending(name, fields, 0)
        pending.epoch = self._motion_epoch
        pending.result = Result("busy")
        self._stats["busy"] += 1
        return pending

    def _enqueue(self, name: str, fields: dict, config=None) -> Pending:
        rule = G.ACK_RULES.get(name)
        if rule is None:
            raise ValueError(f"{name} is not a command")
        cmd_id = self._next_cmd_id
        self._next_cmd_id = cmd_id % 0xFFFFFFFF + 1
        fields["cmd_id"] = cmd_id
        if name in NAMES_STOPS:
            fields.setdefault("stops", self._stops)
        pending = Pending(name, fields, cmd_id, rule, config)
        now_ns = self._clock.monotonic_ns()
        if opens_motion_epoch(name, fields):
            self._open_epoch(pending)
        pending.epoch = self._motion_epoch
        kind = priority_kind(name, fields)
        if kind is not None:
            self._supersede_unsent()
            if not any(priority_kind(p.name, p.fields) == kind for p in self._pending.values()):
                self._write_command(pending, now_ns)        # the priority lane: past the window
                return pending
        elif not self._hb_sent and not _needs_heartbeat(pending):
            self._end_held_motion("busy")    # it would have waited behind them: nothing overtakes a command
        self._unsent.append(pending)
        self._send_queued(now_ns)
        return pending

    def _open_epoch(self, opener: Pending) -> None:
        """A new motion epoch for ``opener``: every TRAJ of an older one still unanswered is ``superseded``."""
        self._settle_epochs()
        self._motion_epoch += 1
        if priority_kind(opener.name, opener.fields) is not None:
            self._epoch_stopped = self._motion_epoch
        else:
            self._epoch_open[self._motion_epoch] = opener
        superseded = [p for p in self._pending.values() if p.name == "TRAJ"]
        superseded += [p for p in self._unsent if p.name == "TRAJ"]
        for p in superseded:
            self._pending.pop(p.cmd_id, None)
            p.result = Result("superseded", 0, tuple(p.replies))
            self._stats["superseded"] += 1
        self._unsent = collections.deque(p for p in self._unsent if p.name != "TRAJ")
        if not any(_needs_heartbeat(p) for p in self._unsent):
            self._held_since_ns = None

    def _settle_epochs(self) -> None:
        """Decide the epochs whose MODE or JUMP has been answered."""
        for opened, opener in list(self._epoch_open.items()):
            if opener.done:
                del self._epoch_open[opened]
                if opener.result.ok:
                    self._epoch_taken = max(self._epoch_taken, opened)

    def _supersede_unsent(self) -> None:
        """A priority command is the latest intent: every command queued before it and not yet written ends
        ``busy`` and is never written."""
        superseded, self._unsent = list(self._unsent), collections.deque()
        self._held_since_ns = None
        for p in superseded:
            p.result = Result("busy", 0, ())
            self._stats["superseded"] += 1

    def _write_command(self, pending: Pending, now_ns: int) -> bool:
        if priority_kind(pending.name, pending.fields) is not None:
            for older in self._pending.values():        # never sent again behind it (review AL-R7)
                if priority_kind(older.name, older.fields) is None:
                    older.fenced = True
        pending.deadline_ns, pending.give_up_ns = now_ns + pending.wait_ns, now_ns + pending.patience_ns
        self._pending[pending.cmd_id] = pending
        return self._send(pending.name, pending.fields)

    def _send_queued(self, now_ns: int) -> None:
        """Send the queue's head while the window has room and, for a motion command, the session's first
        heartbeat has gone out."""
        while self._unsent:
            head = self._unsent[0]
            if self._pending and (head.cmd_id - next(iter(self._pending))) % 0x100000000 >= CMD_WINDOW:
                return
            if _needs_heartbeat(head) and not self._hb_sent:
                if self._held_since_ns is None:
                    self._held_since_ns = now_ns
                return
            self._unsent.popleft()
            self._held_since_ns = None
            if not self._write_command(head, now_ns):
                return

    def _end_held_motion(self, code: str) -> None:
        """Answer every queued motion command ``code``; none of them is ever sent."""
        held = [p for p in self._unsent if _needs_heartbeat(p)]
        if held:
            self._unsent = collections.deque(p for p in self._unsent if not _needs_heartbeat(p))
            self._held_since_ns = None
            for p in held:
                p.result = Result(code, 0, ())
                self._stats["busy" if code == "busy" else "motion_unsent"] += 1

    def _complete(self, pending: Pending, code: str, detail: int) -> None:
        pending.result = Result(code, detail, tuple(pending.replies))
        if code == "ok" and pending.config is not None:
            key_id, value = pending.config
            old = self._config.get(key_id)
            if key_id == _CONFIG_KEYS["collision_scope_add"]:
                self._config[key_id] = value | (old or 0)
            else:
                self._config[key_id] = value if old is None else min(old, value)
        if pending.cmd_id in self._reapply:
            self._reapply.discard(pending.cmd_id)
            if code not in ("ok", "config_loosen"):  # a tighter value already in force is fine
                self._stats["config_refused"] += 1
                log.warning("re-applying CONFIG %s was refused: %s", pending.fields, code)
            if not self._reapply and self._phase == "reapplying":
                self._become_ready()

    def _tick(self, read_ns: int) -> None:
        """Every deadline, as of ``read_ns``: all that had come from the board by then has been read. The program may stand still
        at any moment, and then its deadlines are over at once while the answers lie in the port; each new one begins now."""
        now_ns = self._clock.monotonic_ns()
        if self._held_since_ns is not None and read_ns - self._held_since_ns >= int(MOTION_HOLD_S * _NS_PER_S):
            self._end_held_motion("link_stale")     # what the board answers a motion with no heartbeat
        if self._timer_ns is not None and read_ns >= self._timer_ns:
            if self._phase == "probing":
                self._send("PROBE", {})
                self._timer_ns = now_ns + int(PROBE_RETRY_S * _NS_PER_S)
            elif self._phase == "hello":
                self._phase = "probing"
                self._send("PROBE", {})
                self._timer_ns = now_ns + int(PROBE_RETRY_S * _NS_PER_S)
            elif self._phase == "arm_spec":
                self._arm_spec_missing("none within the reply time")
                return
        for pending in list(self._pending.values()):
            if read_ns < pending.deadline_ns or pending.cmd_id not in self._pending:
                continue
            if pending.fenced:                          # behind a priority command: never sent again
                del self._pending[pending.cmd_id]
                pending.result = Result("busy", 0, tuple(pending.replies))
                self._stats["busy"] += 1
                continue
            if read_ns < pending.give_up_ns:
                pending.wait_ns *= 2
                pending.deadline_ns = min(now_ns + pending.wait_ns, pending.give_up_ns)
                self._stats["resends"] += 1
                self._send(pending.name, pending.fields)
            else:
                log.warning("%s (cmd_id %d) was never answered", pending.name, pending.cmd_id)
                self._lose_session("busy")
                return
        if (self._phase in ("reapplying", "ready") and self._host_kind == G.HOST_KIND_ARMLINK
                and not self._update_only and not any(p.flash for p in self._pending.values())
                and read_ns - self._last_rx_ns >= int(SILENCE_S * _NS_PER_S)):
            self._lose_session("session")

    # ── what the board sent ────────────────────────────────────────────────
    def _on_frame(self, name: str, fields: dict, arrival_ns: int) -> None:
        if name in ("STATE", "HEALTH"):
            self._on_sample(name, fields, arrival_ns)
        elif name == "EVENT":
            received = Received(name, fields, arrival_ns, self._boot_id)
            if self._phase in ("arm_spec", "reapplying"):
                self._held_events.append(received)
            elif self._phase == "ready":
                self._deliver_event(received)
        elif name == "ACK":
            pending = self._pending.pop(fields["cmd_id"], None)
            if pending is None:
                self._stats["stale_acks"] += 1
            else:
                self._complete(pending, code_name(fields["result"]), fields["detail"])
        elif name == "ERROR":
            self._on_error(fields)
        elif name == "LOG":
            text = sanitise_log_text(fields["text"])
            log.log(_LOG_LEVELS.get(fields["level"], logging.INFO), "board log: %s", text)
        elif name == "PROBE_ACK":
            self._on_probe_ack(fields)
        elif name == "HELLO_ACK":
            self._on_hello_ack(fields, arrival_ns)
        elif name == "ARM_SPEC":
            self._on_arm_spec(fields)
        elif name == "DIAG_CURRENTS":
            if self._phase == "ready":                   # a bench image's record: no session waits for it or ends by it
                self._queue(self._callbacks[name], Received(name, fields, arrival_ns, self._boot_id))
        elif fields.get("cmd_id") in self._pending:
            self._pending[fields["cmd_id"]].replies.append((name, fields))

    def _on_sample(self, name: str, fields: dict, arrival_ns: int) -> None:
        if self._phase == "arm_spec":
            self._arm_spec_missing(f"{name} first")
            return
        if self._phase != "ready":
            self._stats["samples_dropped"] += 1
            return
        if self._boot_due:
            ack = self.session.hello_ack
            log.warning("EVENT boot of boot_id %08x did not arrive; delivered from HELLO_ACK", self._boot_id)
            self._stats["boot_made"] += 1
            made = {"board_us": 0, "code": _codes.BOOT, "cmd_id": 0, "joint_mask": 0, "reserved": 0,
                    "data": [ack["reset_reason"], ack["torque_mask"], 0, 0]}
            self._deliver_event(Received("EVENT", made, arrival_ns, self._boot_id))
        if name == "STATE":
            self._stops = fields["stops"]
        self._queue(self._callbacks[name], Received(name, fields, arrival_ns, self._boot_id))

    def _deliver_event(self, received: Received) -> None:
        if received.fields["code"] == _codes.BOOT:
            self._boot_due = False
        self._queue(self._callbacks["EVENT"], received)

    def _on_error(self, fields: dict) -> None:
        code = code_name(fields["code"])
        if fields["code"] == _codes.SESSION and self._phase in ("arm_spec", "reapplying", "ready"):
            self._lose_session("session")
            return
        pending = self._pending.pop(fields["related_cmd_id"], None) if fields["related_cmd_id"] else None
        if pending is not None:
            self._complete(pending, code, 0)
        else:
            log.warning("board error %s for message type 0x%02x", code, fields["related_type"])

    # ── plumbing ───────────────────────────────────────────────────────────
    def _send(self, name: str, fields: dict) -> bool:
        """Every frame to the board leaves here (the client's lock held): one writer at a time."""
        wire = frame.encode_frame(pack(name, fields, self._seq))
        self._seq = (self._seq + 1) & 0xFFFF
        if not self._flushed:
            wire = frame.FLUSH + wire
            self._flushed = True
        try:
            with self._write_lock:
                self._transport.write(wire)
        except OSError as exc:
            self._fail(exc)
            return False
        return True

    def _fail(self, exc: Exception) -> None:
        log.error("the board's port failed: %s", exc)
        self._drop_session()
        self._phase = "failed"
        self._refusal = "no_board"
        self._timer_ns = None
        self._set_link("lost", "no_board")

    def _on_transport_error(self, exc: Exception) -> None:
        with self._lock:
            if self._phase != "closed":
                self._fail(exc)
            self._cond.notify_all()
        self._deliver()                 # the reader thread (or the pumping one), on its way out

    def _set_link(self, state: str, code: str) -> None:
        self.link_state = state
        if (state, code) != self._link:
            self._link = (state, code)
            self._queue(self._on_link_state, state, code)

    def _queue(self, callback, *args) -> None:
        if callback is not None:
            self._out.append((callback, args))

    def _deliver(self) -> None:
        """Run the queued callbacks in order on this thread, which feeds the client (a callback's own calls add
        to the queue and are run by this loop, never nested ahead of it)."""
        me = threading.get_ident()
        if self._delivering_on == me:
            return
        self._delivering_on = me
        try:
            while True:
                with self._lock:
                    batch, self._out = self._out, []
                if not batch:
                    return
                for callback, args in batch:
                    callback(*args)
        finally:
            self._delivering_on = None

    def _deliver_unless_threaded(self) -> None:
        """Without a reader thread the caller is the one thread that drives the client: it delivers. With one,
        only the reader does."""
        if not self._reader:
            self._deliver()

    def _refuse_inside_callback(self, name: str) -> None:
        if self._delivering_on == threading.get_ident():
            raise RuntimeError(f"BoardClient.{name}() waits for the board and cannot run inside a board-client "
                               "callback: the thread running the callback is the one that reads the board")

    def _wait_for(self, done, deadline_ns=None) -> bool:
        """Until ``done()``: on the reader thread's progress, or (no reader) by pumping the transport."""
        if self._reader:
            with self._cond:
                while not done():
                    if deadline_ns is None:
                        self._cond.wait()
                        continue
                    left = (deadline_ns - self._clock.monotonic_ns()) / _NS_PER_S
                    if left <= 0:
                        return False
                    self._cond.wait(left)
                return True
        while True:
            with self._lock:
                if done():
                    return True
                if self._phase == "closed":
                    return False
            if deadline_ns is not None and self._clock.monotonic_ns() >= deadline_ns:
                return False
            self.pump()
