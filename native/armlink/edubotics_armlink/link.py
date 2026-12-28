# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The arm link's core: the engine's requests, the engine-liveness gate, the teleop relay and the board's stream
(spec B, B14; main spec §8.2–§8.5, §8.7, §8.9, §8.12; appendix protocol §3.8, §5.5).

**The session with the engine.** Nothing is done before the first valid ``I_HELLO`` (``IPC_VERSION`` equal): it is
answered ``I_HELLO_ACK`` with this version, and from then on the engine's frames are taken. A hello of another
version is answered with this version (the engine refuses ``ipc_version``) and the wait goes on; a second hello
after the session began is answered with ``ipc_version`` 0 — refused — and changes nothing (one client per
process). No valid hello within ``IPC_HELLO_WAIT_S`` (120 s), a frame begun and not completed within
``FRAME_COMPLETE_S`` (2.0 s), or a frame beyond ``IPC_MAX_BODY`` is exit 4. The engine's end closing is the end:
exit 0 after a session (the station restarts the pair), 4 before one.

**The engine-liveness gate** (main spec §8.5). Every ``I_HEARTBEAT`` makes exactly one board HEARTBEAT, at once,
and the arm link never sends one of its own. Its receipt (the arm link's clock, right after ``recv_bytes``) is the
engine's last sign of life: ``ENGINE_SILENT_S`` (1.0 s) after it, the relay stops — teleop LOST ``engine_silent`` —
and every ``I_SETPOINT`` is dropped until a fresh heartbeat (none before the first). The arm link sends NO stop of its
own in any mode: the board's heartbeat watchdog latches ``link_lost`` / ``teleop_lost`` / ``setpoint_lost`` by mode,
once and deterministically, 1.0 s after the last heartbeat it received — which the arm link forwarded on receipt, so
its own clock runs out first. Should the board's latch reach the arm link first anyway (two threads, one race), a
watchdog latch while the engine has been silent half the window is reported ``engine_silent`` all the same.

**Teleop** (OFF → PREPARED → ON → LOST; ``teleop.py`` holds the rules). ``teleop_prepare``: without a leader it answers
``leader_absent`` at once and reads nothing (owner R6); else the leader's fingerprint (read-only, never repaired),
then ``PREPARE_READS`` readings at the relay's period, the stillness estimate and the range check (every reading
within ``LEADER_RANGE_MARGIN_TICKS`` of the follower's window, the last within the handover bound) → PREPARED, the
leader read ≈ 100 Hz from then on (``I_LEADER``) and no setpoint. A reading past the margin also ends a PREPARED that
an earlier PREPARE left (spec C's PREPARE → glide → PREPARE), as the relay would. ``teleop_on``:
a PREPARE at most 10 s old (``teleop_prepare_stale``), a whole follower STATE (``busy``) and a whole leader sample
(``leader_lost``) at most 50 ms old, every joint within the bound of the mapped leader, the claw by its goal (``follows_from``)
(``teleop_not_synced``, ``detail`` the first joint), then the board's MODE TELEOP. **The same is judged once more, by what
the first setpoint is made of and in the hold that sends it** (owner, 2026-12-24,
``D-20261224-first-step-of-a-teleop-start``), and a third time when the board has answered that it arrived; with that teleop is
ON and the answer ``ok`` (``op_teleop_on``). Refused, teleop stays PREPARED, and a MODE HOLD puts the board back: the one MODE
the arm link sends by itself, to take its own back, also when the board hears of a given-up start only later. While ON every relay read sends one SETPOINT of the clamped mapped leader, and none of them is judged
(a read with a servo missing sends nothing: the board holds and
its stream watchdog latches after ``T_STREAM``). ON is set only when nothing changed teleop while the MODE was on its way (a
generation counter): a latch, a lost link or the engine's stop during that wait leaves teleop as it left it. The
engine's setpoints never reach the board while teleop is PREPARED or ON, while a MODE TELEOP is on its way or while
the newest STATE says TELEOP: the relay owns them. ``teleop_off``, a MODE HOLD, a STOP or a TORQUE_OFF from the
engine end it OFF. Every latch set while PREPARED or ON that was not set at PREPARE (a bit cleared since counts as
new) ends it LOST with that latch's code (no automatic resume, ever); so do a board restart (``restart_hold``),
the board link leaving ``ok`` (``link_lost``), the leader's port failing (``leader_lost``), the engine's silence
(``engine_silent``) and a whole leader reading with a joint more than ``LEADER_RANGE_MARGIN_TICKS`` (10°) past the
follower's window (``leader_out_of_range``, owner decision A: nothing is sent for it, and the joint rides an arm-link
``I_EVENT`` of that code, since ``I_TELEOP_STATE`` has no detail). Recovery is the engine's: CLEAR_LATCH, PREPARE, the
sync glide (a ``traj`` of purpose ``sync_glide``: a JUMP under the board client's motion epoch, which ends a rail
message in flight ``superseded``), ``teleop_on``.

**The board's stream.** A STATE whose ``missed_mask`` is 0 is forwarded as ``I_FOLLOWER`` (``arrival_mono_ns`` the
transport's stamp); one with a servo missing never is (counted in ``I_HEALTH.partial_samples``, FX-E2). Events,
health and link states are forwarded in the order the board client delivers them (``boot`` before the first sample
of its ``boot_id``). A rail message's abort is the arm-link event ``traj_aborted``; ``superseded`` has no code and is
never put on the pipe. The CONFIG the engine tightened is remembered per key and applied to a re-discovered
follower before its first sample is forwarded (FX-E8; the board client re-applies it within its own sessions).

**The stop class.** The engine's STOP, TORQUE_OFF, MODE HOLD and ``teleop_off`` never wait behind another request
(B13a's priority lane, spec C's C6-01b): the IPC reader handles each on receipt — teleop ends OFF, the board command
is submitted at once (never waiting) — and only its answer is waited for, by the timers (``finish_priority``),
the reply matched to its request id. Each one moves a fence: a motion request (``energise``, ``traj``, MODE SETPOINT,
``teleop_prepare``, ``teleop_on``) the engine sent before it and that has not reached the board is answered and
never sent (``busy``; a traj ``ok`` with ``detail`` 1, not executed), checked and submitted in one hold of the core's
lock so it can never land after the stop. **That holds after a standstill of this process too:** the worker gets a request
only once nothing lies behind it in the pipe (``_nothing_behind_them``). It took one up as soon as it was read, while a stop
that came seconds later lay unread behind it, and a limp arm came under power in somebody's hands.

**The stops an order knows of.** Every request that gives power or motion or clears a latch names the board's ``stops`` as the
engine had read them, and that number goes to the board as it came, never a newer one of our own: the arm link knows of a
STOP before the engine does, and would vouch for an order it never judged. Both MODEs of a teleoperation's start carry it.

**Threads and stepping.** The same methods run on the process's threads (``run``) and stepped on one thread under
an injected clock (the logic tests): ``on_frame`` (the IPC reader: heartbeats, setpoints, the stop class),
``look_after_the_leader`` (its own thread), ``supervise`` (the searches), ``run_requests`` (the request worker: every other request, one at a time, in order; one that waits for the board
never holds back a heartbeat or a stop), ``relay_tick`` (the relay), the board client's callbacks (its reader),
``poll`` (the supervisor's timers and the stop class's replies), ``flush_outbound`` (the sender; the process ends
after ``shutdown`` only once its reply is written, ``Outbound.idle``). Nothing here holds the core's lock across a
wait for the board or the leader.
"""

from __future__ import annotations

import collections
import functools
import logging
import math
import threading
from typing import Optional
import weakref

from edubotics_boardproto import _generated as G
from edubotics_boardproto import arm_spec_gen as spec
from edubotics_boardproto import codes as _codes
from edubotics_boardproto import convert

from . import board_client as bc
from . import clock as _clock
from . import dfu, ipc
from . import leader as L
from . import mapping
from . import rail as R
from . import teleop as T

log = logging.getLogger("edubotics_armlink.link")

ENGINE_SILENT_S = 1.0               # main spec §8.5
REDISCOVER_S = 2.0                  # O3: a failed follower link is searched for again this often, an idle leader asked for
REQUEST_WAIT_S = 1.8                # the arm link's own wait for one board answer (inside REQUEST_TIMEOUT_S 2.0)
RING_CHUNK = 50                     # read_state_ring: snapshots per DIAG_STATE_RING command
RING_ITEMS = 1000                   # the board's ring (10 s at 100 Hz)
_NS_PER_S = 1_000_000_000
_SILENT_NS = int(ENGINE_SILENT_S * _NS_PER_S)
_ATTRIBUTE_NS = _SILENT_NS // 2     # a watchdog latch after this much engine silence is the engine's
_HELD_NS = 200_000_000              # a stop held for the update's next chunk goes out by itself after this
_ALL = (1 << len(spec.SERVO_IDS)) - 1
LINK_NUMBER = G.ENUMS["link_state"]
_PURPOSE_NAME = {number: name for name, number in G.ENUMS["traj_purpose"].items()}
_KERNEL_TELEOP = G.ENUMS["kernel_state"]["teleop"]
_CODE_NAME = {c.value: c.name for c in _codes.CODES}
_CODE_NAME[_codes.RESULT_OK] = "ok"
_SUPERSEDED_DETAIL = 1              # a traj whose JUMP a newer motion command overtook: ok, never shown
_STOP_CLASS = frozenset({"stop", "torque_off", "teleop_off"})   # and mode HOLD: handled on receipt (MAJOR-2)


def code_value(name: str) -> int:
    """A code's number (``ok`` 0)."""
    return 0 if name == "ok" else _codes.BY_NAME[name].value


class Reply:
    """What one request answers: a code, its detail, the op payload and the sentence's parameters; ``after`` runs
    once the reply is queued (shutdown: the process may end only then)."""

    __slots__ = ("code", "detail", "payload", "params", "after")

    def __init__(self, code: str = "ok", detail: int = 0, payload: bytes = b"", params: Optional[dict] = None,
                 after=None):
        self.code = code
        self.detail = detail
        self.payload = payload
        self.params = params
        self.after = after


class ArmLink:
    """The arm link of one engine client (see the module docstring)."""

    def __init__(self, conn, *, clock=_clock.SYSTEM, sleep=None, relay_tick: Optional[str] = None,
                 leader_scan=None, rediscover=None, open_for_update=None,
                 outbound_capacity: int = ipc.IPC_OUT_QUEUE_ITEMS):
        self._conn = conn
        self._clock = clock
        self._sleep = sleep if sleep is not None else clock.sleep
        self.frame_watch = ipc.FrameWatch()
        self.reader = ipc.FrameReader(conn, clock, self.on_frame, self.frame_watch, self._nothing_behind_them)
        self.outbound = ipc.Outbound(outbound_capacity, clock)
        self._lock = threading.RLock()
        self._read = []                     # requests with more in the pipe behind them; the IPC reader's alone
        self._requests = collections.deque()
        self._requests_ready = threading.Condition(self._lock)
        self._in_request = False
        self._started_ns = clock.monotonic_ns()
        self._session = False
        self._exit: Optional[int] = None
        self._shutdown_due = False
        self._last_hb_ns: Optional[int] = None
        # the follower
        self._client: Optional[bc.BoardClient] = None
        self._rail: Optional[R.Rail] = None
        self.follower_device: Optional[str] = None      # the port the board has, or had last
        self._follower_code = "no_board"
        self.reader_threads = False         # run(): every board client reads on a thread of its own
        self._forwarding = False            # False while the remembered CONFIG is applied to a new client
        self._rediscover = rediscover
        self._next_rediscover_ns: Optional[int] = None
        self._config = {}                   # key name → the tightest value the board accepted
        self._state = None                  # the newest whole STATE (board_client.Received) …
        self._state_ns = 0                  # … and when the board took it (this PC's clock)
        self._board_clock = _clock.BoardClock()
        self._state_any = None              # the newest STATE, a partial one too
        self._latch_base = 0               # the latch bits at PREPARE, less every bit cleared since (MAJOR-1)
        self._boot_id = None
        self._boot_of = weakref.WeakKeyDictionary()   # board client → its newest EVENT boot (Received), also before attach
        self._sent_boot_id = None           # the boot_id the engine last heard EVENT boot of
        # the leader
        self._leader: Optional[L.LeaderLink] = None if leader_scan is None else leader_scan.leader
        self._leader_scan = leader_scan
        self._next_leader_look_ns = 0
        self._leader_lock = threading.Lock()  # one leader transaction at a time (PREPARE, a relay read)
        self._leader_state = "absent"
        self._leader_reading = None         # (asked_ns, action_q or None, ok_mask) of the newest reading
        self._leader_seq = 0
        # teleop
        self.teleop_state = T.OFF
        self.teleop_code = "ok"
        self._prepared_at: Optional[int] = None
        self._teleop_gen = 0                # moves with every change of the teleop state
        self._missing: tuple = ()           # the servos that do not answer of a leader the scan found in part
        self._on_cmd_id = 0                 # the MODE TELEOP that began ON: STATEs before it are never judged
        self._teleop_cmd_pending = 0        # a MODE TELEOP no STATE reflects yet: the board may be entering TELEOP
        self._gave_up = False               # the last start was refused after the board had been asked: a TELEOP is nobody's
        self._taking_back = None            # the MODE HOLD that ends such a one (Pending)
        # the engine's stop-class requests (stop, torque_off, mode hold, teleop_off): handled on receipt
        self._fence = 0                     # moves with each; a motion request received before it is never sent
        self._req_fence = 0                 # the fence the request being answered was received under
        self._req_ns = 0                    # and the earliest instant the engine can have sent it
        self._priority = []                 # (req, pending, deadline_ns): sent, the answer not yet replied
        self._ema = T.SlopeEma()
        self._sp_seq = 0
        self.tick = T.make_tick(relay_tick or T.RELAY_TICK)
        self.relay_paused = False           # dev/test hook: the relay thread stalls (B14 acceptance 1)
        self.before_mode_teleop = None      # dev/test hook: runs between teleop_on's checks and its MODE submit
        # the firmware update (dfu.py): one at a time, its four requests on the worker
        self._open_for_update = open_for_update    # () → discovery.FollowerLink, update-only, of a board refused as too old
        self._update: Optional[_Update] = None
        self._confirmer = dfu.Confirmer(clock)
        self.stats = collections.Counter()

    # ── the follower and the leader ────────────────────────────────────────
    def board_client_factory(self, transport) -> bc.BoardClient:
        """A board client whose callbacks reach this core while it is the current one."""
        holder = []

        def on_state(received):
            self._on_board_state(holder[0], received)

        def on_health(received):
            self._on_board_health(holder[0], received)

        def on_event(received):
            self._on_board_event(holder[0], received)

        def on_link_state(state, code):
            self._on_board_link(holder[0], state, code)

        def on_currents(received):
            self._on_board_currents(holder[0], received)

        client = bc.BoardClient(transport, clock=self._clock, on_state=on_state, on_health=on_health,
                                on_event=on_event, on_link_state=on_link_state, on_currents=on_currents)
        holder.append(client)
        return client

    def attach_follower(self, device: Optional[str], client: Optional[bc.BoardClient], code: str = "ok") -> None:
        """The follower's board client (already connected) or none (``code``: discovery's verdict). A client that
        replaces another (O3) reads on its own thread from here on when the process runs threaded."""
        log.info("follower %s on %s", code if client is None else "ok", device)
        with self._lock:
            self._client, self.follower_device = client, device
            self._follower_code = code if client is None else "ok"
            self._rail = None if client is None else R.Rail(client)
            if self._rail is not None:
                self._rail.on_abort = self._on_rail_abort
            self._forwarding = client is not None and not self._config
            self._state = self._state_any = None
            # A new client numbers its commands from 1 and its board's latches start over: whatever was pending on the
            # old one (a MODE TELEOP on its way, the latch baseline, ON's MODE) means nothing here, whenever the new
            # board's boot event arrives.
            self._teleop_cmd_pending = self._on_cmd_id = 0
            self._taking_back = None
            self._latch_base = 0
            boot = None if client is None else self._boot_of.get(client)
            if boot is not None:
                self._boot_id = boot.boot_id
        self._send_boot()
        if client is not None and self.reader_threads:
            client.start()
        if client is not None and self._config:
            for key, value in self._config.items():       # FX-E8: before the first sample is forwarded
                result = client.config_tighten(key, value)
                if not result.ok and result.code != "config_loosen":
                    log.warning("re-applying CONFIG %s=%s to the new follower was refused: %s", key, value,
                                result.code)
            with self._lock:
                self._forwarding = True
        self._send_link_state()

    def attach_leader(self, link: Optional[L.LeaderLink]) -> None:
        with self._lock:
            self._leader = link
            self._leader_state = "ok" if link is not None else "absent"
        self._send_link_state()

    @property
    def client(self) -> Optional[bc.BoardClient]:
        return self._client

    @property
    def rail(self) -> Optional[R.Rail]:
        return self._rail

    @property
    def leader(self) -> Optional[L.LeaderLink]:
        return self._leader

    # ── frames from the engine ─────────────────────────────────────────────
    def on_frame(self, body: bytes, arrival_ns: int) -> None:
        """One frame from the engine, stamped ``arrival_ns`` right after it was received."""
        try:
            name, fields = ipc.decode(body)
        except ValueError:
            self.stats["bad_frames"] += 1
            return
        if name == "I_HELLO":
            self._on_hello(fields)
            return
        if not self._session:
            self.stats["before_hello"] += 1
            return
        if name == "I_HEARTBEAT":
            self._on_heartbeat(arrival_ns)
        elif name == "I_SETPOINT":
            self._on_setpoint(fields, arrival_ns)
        elif name == "I_REQUEST":
            self._on_request(fields["req"], fields["op"], bytes(fields["op_payload"]))
        else:
            self.stats["unexpected_frames"] += 1

    def _on_hello(self, fields: dict) -> None:
        if self._session:
            log.warning("a second I_HELLO on the pipe (engine pid %d) was refused", fields["engine_pid"])
            self.stats["hellos_refused"] += 1
            self.outbound.put("I_HELLO_ACK", {"ipc_version": ipc.REFUSED_VERSION,
                                              "armlink_version": ipc.ARMLINK_VERSION})
            return
        self.outbound.put("I_HELLO_ACK", {"ipc_version": ipc.IPC_VERSION, "armlink_version": ipc.ARMLINK_VERSION})
        if fields["ipc_version"] != ipc.IPC_VERSION:
            log.warning("I_HELLO of IPC version %d (this arm link speaks %d)", fields["ipc_version"], ipc.IPC_VERSION)
            return
        log.info("engine session (pid %d)", fields["engine_pid"])
        self._session = True
        self._send_link_state()
        self._send_teleop_state()
        self._send_boot()                          # before the first sample of its boot_id (FX-A6)

    def _on_heartbeat(self, arrival_ns: int) -> None:
        with self._lock:
            self._last_hb_ns = arrival_ns
            client = self._client
        self.stats["heartbeats_in"] += 1
        if client is not None and client.heartbeat():
            self.stats["heartbeats_out"] += 1

    def engine_silent(self, now_ns: int) -> bool:
        last = self._last_hb_ns
        return last is None or now_ns - last >= _SILENT_NS

    def _on_setpoint(self, fields: dict, arrival_ns: int) -> None:
        if self.engine_silent(arrival_ns):
            self.stats["sp_dropped_silent"] += 1
            return
        span_us = fields["span_us"]
        v_ff = None if span_us == 0 else fields["v_ff"]
        with self._lock:                                      # decided and sent in one hold, as the relay does
            if self.teleop_state in T.RELAYING or self._board_may_be_in_teleop():
                self.stats["sp_dropped_teleop"] += 1           # the relay owns the board's setpoints
                return
            client = self._client
            if client is None:
                self.stats["sp_dropped_no_board"] += 1
                return
            made = convert.setpoint_frame(fields["q"], v_ff, span_us / 1e6, mode="setpoint", stats=self.stats)
            if made is None:
                return
            self._sp_seq = (self._sp_seq + 1) & 0xFFFFFFFF
            sent = client.setpoint({"seq": self._sp_seq, "tick": made.tick, "v_ff": made.v_ff,
                                    "span_us": made.span_us})
        if sent:
            self.stats["sp_sent"] += 1

    def _board_may_be_in_teleop(self) -> bool:
        """The board is in TELEOP or may be entering it: the newest STATE says TELEOP, or a MODE TELEOP no STATE
        reflects yet is on its way (with the core's lock held)."""
        state = self._state_any
        if state is not None and state.fields["kernel_state"] == _KERNEL_TELEOP:
            return True
        return self._teleop_cmd_pending != 0

    # ── the engine's requests: the stop class on receipt, the rest in order ─
    def _on_request(self, req: int, op: int, payload: bytes) -> None:
        """A request as it arrives (the IPC reader). STOP, TORQUE_OFF, MODE HOLD and ``teleop_off`` are handled here
        and now, never behind another request: teleop ends, the command goes onto the board client's priority lane,
        and only its answer is waited for (``finish_priority``). Every other request queues for the worker, with the
        fence it arrived under, as soon as nothing lies behind it."""
        name = ipc.OP_NAMES.get(op)
        if name == "mode":
            try:
                mode = ipc.decode_op_fields("mode", payload)["value"]
            except ipc.OpError:
                self._reply(req, Reply("bad_length"))
                return
            if mode == G.MODE_HOLD:
                self._stop_class(req, name, payload)
                return
            if mode != G.MODE_SETPOINT:
                self._reply(req, Reply("bad_mode"))           # teleop only through teleop_on
                return
        elif name in _STOP_CLASS:
            self._stop_class(req, name, payload)
            return
        self._read.append((req, op, payload, self._fence, self.reader.empty_ns))

    def _nothing_behind_them(self) -> None:
        """The pipe is empty: no stop lies in it that would overtake the requests that were read."""
        if self._read:
            with self._lock:
                self._requests.extend(self._read)
                self._requests_ready.notify()
            self._read.clear()

    def _stop_class(self, req: int, name: str, payload: bytes) -> None:
        """One stop-class request (see ``_on_request``). In one hold of the core's lock: the fence moves (a motion
        request received before this one is answered and never sent), teleop PREPARED or ON ends OFF (the relay sends
        nothing after), and the board command is submitted — never waiting (B13a's priority lane)."""
        try:
            if name == "stop":
                command = ("STOP", {"kind": ipc.decode_op_fields("stop", payload)["value"]})
            elif name == "torque_off":
                command = ("TORQUE_OFF", {"mask": ipc.decode_op_fields("torque_off", payload)["value"] & _ALL})
            else:
                command = ("MODE", {"mode": G.MODE_HOLD})    # mode hold; teleop_off only when TELEOP may be on
        except ipc.OpError:
            self._reply(req, Reply("bad_length"))
            return
        reply = None
        with self._lock:
            self._fence += 1
            # teleop_off holds the board when TELEOP is on or may be coming (a teleop_on's MODE on its way)
            teleop_may_run = self.teleop_state == T.ON or self._board_may_be_in_teleop()
            if self.teleop_state in T.RELAYING:
                self._set_teleop(T.OFF, "ok")
            client = self._client
            if name == "teleop_off" and not teleop_may_run:
                reply = Reply("ok")
            elif self._update is not None:
                self._update.held.append((req, command))     # the arm is limp; sent before the next chunk
                return
            elif client is None:
                reply = Reply(self._follower_code)
            else:
                pending = client.submit(*command)
                self._priority.append((req, pending, self._clock.monotonic_ns() + int(REQUEST_WAIT_S * _NS_PER_S)))
        if reply is not None:
            self._reply(req, reply)
        else:
            self.finish_priority(self._clock.monotonic_ns())

    def finish_priority(self, now_ns: int) -> None:
        """Reply to every stop-class request the board answered, or ``busy`` at its deadline (never waits)."""
        ready = []
        with self._lock:
            waiting = []
            for req, pending, deadline in self._priority:
                if pending.done:
                    ready.append((req, self._result_reply(pending.result)))
                elif now_ns >= deadline:
                    ready.append((req, Reply("busy")))
                else:
                    waiting.append((req, pending, deadline))
            self._priority = waiting
        for req, reply in ready:
            self._reply(req, reply)

    def _reply(self, req: int, reply: Reply) -> None:
        self.outbound.put("I_REPLY", {"req": req, "code": code_value(reply.code), "detail": reply.detail & 0xFFFF,
                                      "op_payload": ipc.with_params(reply.payload, reply.params)})
        if reply.after is not None:
            reply.after()

    def _result_reply(self, result) -> Reply:
        """The reply of a board command's result (a TRAJ or MODE overtaken by a newer motion command: ``ok``,
        ``detail`` 1 — not executed, no ``traj_done`` follows)."""
        if result.code == "superseded":
            return Reply("ok", _SUPERSEDED_DETAIL)
        return Reply(result.code, result.detail, params=self._refusal_params(result.code, result.detail))

    # ── the board client's callbacks (its feeding thread; never block) ─────
    def _on_board_state(self, client, received) -> None:
        update = self._update
        if update is not None and client is update.client:
            update.state = received
        if client is not self._client:
            return
        f = received.fields
        self.tick.on_state()
        if self._rail is not None:
            self._rail.on_state(received)
        lost = None
        with self._lock:
            self._state_any = received
            taken_ns = self._board_clock.taken_ns(f["board_us"], received.arrival_mono_ns, received.boot_id)
            if f["missed_mask"] == 0:
                self._state, self._state_ns = received, taken_ns
            # A latch bit is judged against the bits at PREPARE (a bit cleared since leaves the baseline, so setting
            # it again is new): never against a later STATE, which would take a latch that arrived meanwhile in.
            new_bits = f["latch_mask"] & ~self._latch_base
            self._latch_base &= f["latch_mask"]
            if new_bits and self.teleop_state in T.RELAYING:
                code = T.lost_code(new_bits, self._silent_for(received.arrival_mono_ns) >= _ATTRIBUTE_NS)
                if code is not None:
                    lost = code
            elif (self.teleop_state == T.ON and f["kernel_state"] != _KERNEL_TELEOP and not f["latch_mask"]
                  and R.applied(self._on_cmd_id, f["last_cmd_id"])):
                lost = "teleop_lost"            # TELEOP ended without a latch and without the engine asking
            if self._teleop_cmd_pending and R.applied(self._teleop_cmd_pending, f["last_cmd_id"]):
                self._teleop_cmd_pending = 0    # the board answered it: from here the STATE's kernel_state tells
            if (self._gave_up and f["kernel_state"] == _KERNEL_TELEOP and not self._priority      # no stop of the engine's under way
                    and self._knows_the_taking_back(f["last_cmd_id"])):
                self._taking_back = client.submit("MODE", {"mode": G.MODE_HOLD})
            forward = self._forwarding and self._session
        if lost is not None:
            self._lose(lost)
        if f["missed_mask"]:
            self.outbound.count_partial()
        elif forward:
            self.outbound.put("I_FOLLOWER", follower_fields(received))

    def _knows_the_taking_back(self, last_cmd_id: int) -> bool:
        """Whether a STATE that says TELEOP was sent behind our last HOLD, or there was none that worked. One from before it can be
        handed over behind its answer, and a second HOLD would stop what the app has begun since."""
        back = self._taking_back
        return back is None or back.done and (not back.result.ok or R.applied(back.cmd_id, last_cmd_id))

    def _silent_for(self, now_ns: int) -> int:
        last = self._last_hb_ns
        return now_ns if last is None else now_ns - last

    def _on_board_health(self, client, received) -> None:
        if client is not self._client or not (self._forwarding and self._session):
            return
        fields = dict(received.fields)
        fields.update(arrival_mono_ns=received.arrival_mono_ns, partial_samples=0, ipc_dropped=0)
        self.outbound.put("I_HEALTH", fields)

    def _on_board_currents(self, client, received) -> None:
        """Passed on for the bench's records, of every cycle that has them; nothing here looks at them."""
        if client is self._client and self._forwarding and self._session:
            self.outbound.put("I_CURRENTS", dict(received.fields, arrival_mono_ns=received.arrival_mono_ns))

    def _on_board_event(self, client, received) -> None:
        f = received.fields
        if f["code"] == _codes.BOOT:
            self._boot_of[client] = received
        if client is not self._client:
            return
        restart = False
        with self._lock:
            if f["code"] == _codes.BOOT:
                if self._boot_id is not None and received.boot_id != self._boot_id and (
                        self.teleop_state in T.RELAYING
                        or (self.teleop_state == T.LOST and self.teleop_code == "link_lost")):
                    restart = True
                self._boot_id = received.boot_id
                self._latch_base = 0
                self._teleop_cmd_pending = 0
        if restart:
            # A board restart shows first as the link's silence; the new session's boot_id names the cause, and a
            # teleop the link loss ended LOST is reported again with it (main spec §8.3: restart_hold).
            self._set_teleop(T.LOST, "restart_hold")
        if f["code"] == _codes.BOOT:
            self._send_boot()
        elif self._session:
            self.outbound.put("I_EVENT", board_event_fields(received))

    def _send_boot(self) -> None:
        """EVENT boot to the engine, once per boot_id it has not heard of (before that boot_id's first sample): the newest start of
        the board we have now, looked up in the hold that tells it. One handed over here could be out of date by then."""
        with self._lock:
            received = None if self._client is None else self._boot_of.get(self._client)
            if received is None or not self._session or received.boot_id == self._sent_boot_id:
                return
            self._sent_boot_id = received.boot_id
            self.outbound.put("I_EVENT", board_event_fields(received))

    def _on_board_link(self, client, state: str, code: str) -> None:
        if client is not self._client:
            return
        if state != "ok":
            with self._lock:
                relaying = self.teleop_state in T.RELAYING
            if relaying:
                self._lose("link_lost")
        if client.failed:
            log.warning("the follower's port failed; looking for it again every %.1f s", REDISCOVER_S)
            self._next_rediscover_ns = self._clock.monotonic_ns()
        self._send_link_state(code)

    def _on_rail_abort(self, cause: str) -> None:
        """A rail message aborted (its frame refused or lost): the arm-link event ``traj_aborted``. Never blocks,
        never submits (``rail.on_abort``'s rule)."""
        cause_value = 0 if cause == "superseded" else code_value(cause) if cause in _codes.BY_NAME else 0
        self.outbound.put("I_EVENT", ipc.armlink_event("traj_aborted", self._clock.monotonic_ns(),
                                                       data=(cause_value, 0, 0, 0)))

    # ── teleop ─────────────────────────────────────────────────────────────
    def _set_teleop(self, state: str, code: str = "ok") -> None:
        with self._lock:
            if (state, code) == (self.teleop_state, self.teleop_code):
                return
            self.teleop_state, self.teleop_code = state, code
            self._teleop_gen += 1
            if state != T.PREPARED:
                self._prepared_at = None if state != T.ON else self._prepared_at
        log.info("teleop %s (%s)", state, code)
        self._send_teleop_state()

    def _lose(self, code: str) -> bool:
        """PREPARED or ON ends LOST with ``code``; the first cause wins (one lock hold: check and set). True when this
        call ended it."""
        with self._lock:
            if self.teleop_state in T.RELAYING:
                self._set_teleop(T.LOST, code)
                return True
        return False

    # What is told of a state is worked out and queued in one hold of the lock. Three threads tell: a word worked out before
    # another's and queued after it would be the last one, and the app would show a leader that is gone until the next change.
    def _send_teleop_state(self) -> None:
        with self._lock:
            if self._session:
                self.outbound.put("I_TELEOP_STATE", {"state": T.STATE_NUMBER[self.teleop_state],
                                                     "code": code_value(self.teleop_code)})

    def _send_link_state(self, code: str = "ok") -> None:
        with self._lock:
            if not self._session:
                return
            client = self._client
            if client is None:
                follower, code = LINK_NUMBER["absent"], self._follower_code
            else:
                follower = LINK_NUMBER[client.link_state]
            leader = LINK_NUMBER[self._leader_state]
            try:
                value = code_value(code)
            except KeyError:
                value = 0
            self.outbound.put("I_LINK_STATE", {"follower": follower, "leader": leader, "code": value})
            if self._leader is None and self._missing:           # a leader found in part is no leader, and has a reason
                self.outbound.put("I_EVENT", ipc.armlink_event("leader_fingerprint", self._clock.monotonic_ns(), joint_mask=sum(
                    1 << L.LEADER_IDS.index(sid) for sid in self._missing)))

    def _tracker_on(self) -> bool:
        client = self._client
        session = None if client is None else client.session
        return T.tracker_on(None if session is None else session.hello_ack)

    def _bound(self) -> float:
        return T.current_bound_rad(self._tracker_on())

    def relay_tick(self, now_ns: int) -> None:
        """One relay read: the leader sampled once, ``I_LEADER``, and while ON one SETPOINT (see the docstring)."""
        with self._lock:
            if self.teleop_state not in T.RELAYING or self._leader is None or self.relay_paused:
                return
            if self.engine_silent(now_ns):
                return                                    # the supervisor ends it LOST engine_silent
            link = self._leader
        if not self._leader_lock.acquire(blocking=False):
            return                                        # PREPARE holds the bus
        try:
            sample = L.sample(link.bus, self._clock)
        except OSError as exc:
            self._leader_lost(exc, link)
            return
        finally:
            self._leader_lock.release()
        ticks = mapping.follower_ticks(sample.ticks)
        action = mapping.radians(ticks)
        beyond = 0 if ticks is None else T.beyond_margin_joint(ticks)
        if beyond:
            self._lose_out_of_range(beyond, sample.arrival_mono_ns)
        self._publish_leader(sample, action)
        with self._lock:
            if self.teleop_state != T.ON or action is None or self.engine_silent(sample.arrival_mono_ns):
                return                                    # a reading beyond the margin has just ended it
            client = self._client
            if client is None:
                return
            self._relay(client, action, sample.request_mono_ns)

    def _relay(self, client, action, asked_ns: int) -> bool:
        """One SETPOINT of a leader's reading (the lock is held)."""
        made = self._relay_frame(action, asked_ns)
        if made is None:
            return False
        self._sp_seq = (self._sp_seq + 1) & 0xFFFFFFFF
        sent = client.setpoint({"seq": self._sp_seq, "tick": made.tick, "v_ff": made.v_ff, "span_us": 0})
        self.stats["relay_setpoints" if sent else "relay_setpoints_dropped"] += 1
        return sent

    def _lose_out_of_range(self, joint: int, t_ns: int) -> None:
        """A whole leader reading with ``joint`` past the margin while PREPARED or ON (the relay's, or a PREPARE's while
        PREPARED): teleop ends LOST ``leader_out_of_range`` and, only when this call ended it, the joint rides an
        arm-link event of that code — ``I_TELEOP_STATE`` has no detail, as a latch's joints ride the board's event."""
        if self._lose("leader_out_of_range"):
            self.outbound.put("I_EVENT", ipc.armlink_event("leader_out_of_range", t_ns, joint_mask=1 << (joint - 1)))

    def _relay_frame(self, action, t_ns: int):
        """The SETPOINT of a mapped leader reading: clamped like a driver sample, the EMA slope with the tracker on."""
        if not self._tracker_on():
            return convert.setpoint_frame(action, None, 0, mode="teleop", stats=self.stats)
        ticks = convert.command_ticks(action)
        slope = T.slope_rad_s(self._ema.update(ticks, t_ns))
        return convert.setpoint_frame(action, slope, 0, mode="teleop", stats=self.stats)

    def _publish_leader(self, sample, action) -> None:
        with self._lock:
            self._leader_reading = (sample.request_mono_ns, action, sample.ok_mask)
            self._leader_seq = (self._leader_seq + 1) & 0xFFFFFFFF
            seq = self._leader_seq
        ticks = [0 if t is None else t for t in sample.ticks]
        if action is None:
            action_q = [math.nan if t is None else convert.tick_to_rad(t, s)
                        for t, s in zip(sample.ticks, convert.JOINT_SIGNS)]
        else:
            action_q = list(action)
        self.outbound.put("I_LEADER", {"request_mono_ns": sample.request_mono_ns,
                                       "arrival_mono_ns": sample.arrival_mono_ns, "seq": seq,
                                       "ok_mask": sample.ok_mask, "leader_tick": ticks, "action_q": action_q,
                                       "status": list(sample.status)})

    def _leader_lost(self, exc, link) -> None:
        """The port of ``link`` failed. Relay, PREPARE and the look can meet the same dead port: the first one says it, and
        a leader found again meanwhile is none of theirs. Decided and told in one hold; only then is the port let go, and
        with that the scan may find a leader again: nothing said here comes after it."""
        with self._lock:
            if self._leader is not link:
                return
            self._leader = self._leader_reading = None
            self._leader_state = "lost"
            self._lose("leader_lost")
            self.outbound.put("I_EVENT", ipc.armlink_event("leader_lost", self._clock.monotonic_ns()))
            self._send_link_state("leader_lost")
            self._leader_state = "absent"
        log.warning("the leader's port failed: %s", exc)
        if self._leader_scan is not None:
            self._leader_scan.leader = link
            self._leader_scan.lost()                       # closes the bus, event leader_lost
        else:
            try:
                link.bus.close()
            except OSError:
                pass

    # ── the supervisor's timers ────────────────────────────────────────────
    def poll(self, now_ns: int) -> Optional[int]:
        """The timers (see the module docstring): the exit code when the process must end, else None."""
        if self._exit is not None:
            return self._exit
        self.finish_priority(now_ns)
        if self._shutdown_due and self.outbound.idle():   # the shutdown reply written, none in the sender's hands
            return 0
        if not self._session and now_ns - self._started_ns >= int(ipc.IPC_HELLO_WAIT_S * _NS_PER_S):
            log.error("no valid I_HELLO within %.0f s", ipc.IPC_HELLO_WAIT_S)
            return 4
        if self.frame_watch.overdue(now_ns):
            log.error("a frame from the engine was begun and not completed within %.1f s", ipc.FRAME_COMPLETE_S)
            return 4
        with self._lock:
            silent = self.teleop_state in T.RELAYING and self.engine_silent(now_ns)
        if silent:
            self._lose("engine_silent")
        return None

    def supervise(self, now_ns: int) -> None:
        """An image on trial is confirmed (B10); then the two searches, for a failed follower (O3) and for a missing leader (R6). Both
        open ports that are nobody's yet, so they run in one thread, one after the other. That can take long (3 s for a port that answers
        nothing, more for one that opens slowly), so nothing that has a time of its own waits here. While an update runs the board is
        the update's: no search, and a stop that waits for its next chunk goes out when none comes."""
        update = self._update
        if update is not None:
            idle_ns = 0 if update.busy else now_ns - update.touched_ns
            if idle_ns >= int(dfu.STEP_TIMEOUT_S * _NS_PER_S):
                log.warning("the engine left its firmware update")
                self._end_update()
            elif idle_ns >= _HELD_NS:                     # no next chunk takes a stop along
                self._send_held(update)
            return
        client = self._client
        if client is not None:
            self._confirmer.step(client, self._state_any)
        if (self._rediscover is not None and client is not None and client.failed
                and self._next_rediscover_ns is not None and now_ns >= self._next_rediscover_ns):
            self._next_rediscover_ns = now_ns + int(REDISCOVER_S * _NS_PER_S)
            client.release_port()
            found = self._rediscover()
            if found is not None:
                log.info("the follower is back on %s", found.device)
                self.attach_follower(found.device, found.client)
                client.close()                        # no longer ours: its last word, „absent“ without a reason, reaches nobody
                self._next_rediscover_ns = None
        if self._leader is None and self._leader_scan is not None:
            found = self._leader_scan.poll()
            if self._leader_scan.missing != self._missing:
                with self._lock:
                    self._missing = self._leader_scan.missing
                    if found is None:
                        self._send_link_state()
            if found is not None:
                with self._lock:                          # „found“ before a „lost“ of the same leader, as ``_leader_lost`` tells it
                    self.attach_leader(found)
                    self.outbound.put("I_EVENT", ipc.armlink_event("leader_ok", self._clock.monotonic_ns()))

    def look_after_the_leader(self, now_ns: int) -> None:
        """Only the relay and PREPARE read the leader. Between two lessons a PING asks for its PORT: one that failed is let
        go, the app hears it, and the scan finds the leader when its cable is back. An unanswered PING says nothing. So
        too after a teleoperation that was lost: that state lasts until somebody ends it, and a pulled cable leads there. In a
        thread of its own: beside a search it would come when that is over, and a student with both plugs out is sent to the
        wrong cable. On the leader's port it meets the relay and PREPARE, under the one lock they have."""
        if now_ns < self._next_leader_look_ns:
            return
        self._next_leader_look_ns = now_ns + int(REDISCOVER_S * _NS_PER_S)
        with self._lock:
            link = None if self.teleop_state in T.RELAYING else self._leader
        if link is None or not self._leader_lock.acquire(blocking=False):
            return                                        # the relay or PREPARE has it
        lost = None
        try:
            link.bus.ping(L.LEADER_IDS[0])
        except OSError as exc:
            lost = exc
        finally:
            self._leader_lock.release()
        if lost is not None:
            self._leader_lost(lost, link)

    def set_leader_scan(self, scan) -> None:
        """The leader re-scan of owner R6 (``discovery.LeaderScan``), wired once discovery has run."""
        self._leader_scan, self._missing = scan, scan.missing

    def fail(self, code: int) -> None:
        """End the process with ``code`` at the next ``poll`` (a broken stream from the engine)."""
        if self._exit is None:
            self._exit = code

    def send_body(self, body: bytes) -> None:
        """One encoded frame onto the pipe (the one sender's call)."""
        self._conn.send_bytes(body)

    def flush_outbound(self) -> int:
        """Send what waits (the sender's work, stepped): the number of frames sent."""
        sent = 0
        while True:
            body = self.outbound.take(0)
            if body is None:
                return sent
            try:
                self.send_body(body)
            finally:
                self.outbound.sent()
            sent += 1

    def read_ipc(self) -> int:
        """Every whole frame the engine's end holds now (stepped; the IPC reader's work)."""
        n = 0
        try:
            while self.reader.read_once(0.0):
                n += 1
        except EOFError:
            self.end_of_engine()
        except ipc.FrameTooLarge:
            self.fail(4)
        return n

    def end_of_engine(self) -> None:
        """The engine's end closed: exit 0 after a session, 4 before one."""
        log.warning("the engine's end of the pipe closed")
        self.fail(0 if self._session else 4)
        self._lose("engine_silent")

    # ── requests ───────────────────────────────────────────────────────────
    def run_requests(self) -> int:
        """Answer every queued request, in order (the request worker's work). Never nested."""
        if self._in_request:
            return 0
        n = 0
        while True:
            with self._lock:
                if not self._requests:
                    return n
                request = self._requests.popleft()
            self._in_request = True
            try:
                self.answer(*request)
            finally:
                self._in_request = False
            n += 1

    def next_request(self, timeout_s: float):
        """The next queued request (the worker thread's wait), or None."""
        with self._lock:
            if not self._requests:
                self._requests_ready.wait(timeout_s)
            return self._requests.popleft() if self._requests else None

    def answer(self, req: int, op: int, payload: bytes, fence: int, sent_ns: int) -> None:
        """One queued request, answered (``fence``: the stop-class count it arrived under; ``sent_ns``: ``_req_ns``)."""
        self._req_fence, self._req_ns = fence, sent_ns
        name = ipc.OP_NAMES.get(op)
        handler = self._ops().get(name)
        if handler is None:
            reply = Reply("unknown_type")
        else:
            try:
                reply = handler(payload)
            except ipc.OpError as exc:
                log.warning("request %s did not parse: %s", name, exc)
                reply = Reply("bad_length")
            except Exception:  # noqa: BLE001 - one broken request never ends the arm link
                log.exception("request %s failed", name)
                reply = Reply("busy")
        self._reply(req, reply)

    def _ops(self) -> dict:
        """The ops the worker answers (the stop class is answered on receipt, ``_on_request``)."""
        return {"energise": self.op_energise, "traj": self.op_traj, "mode": self.op_mode,
                "clear_latch": self.op_clear_latch, "config": self.op_config,
                "teleop_prepare": self.op_teleop_prepare, "teleop_on": self.op_teleop_on, "fw_info": self.op_fw_info,
                "read_state_ring": self.op_read_state_ring, "shutdown": self.op_shutdown,
                "fw_update_begin": self.op_fw_update_begin, "fw_update_data": self.op_fw_update_data,
                "fw_update_end": self.op_fw_update_end, "fw_update_confirm": self.op_fw_update_confirm}

    def _fenced(self) -> bool:
        """A stop-class request arrived after the request being answered (with the core's lock held)."""
        return self._fence != self._req_fence

    def _board(self):
        """``(client, rail)`` or a refusal: the follower's verdict while there is none."""
        with self._lock:
            client, rail, code = self._client, self._rail, self._follower_code
        if client is None:
            return None, None, Reply(code)
        return client, rail, None

    def _command(self, name: str, fields: Optional[dict] = None, *, fenced_reply: Optional[Reply] = None):
        """One board command, its answer waited for. With ``fenced_reply`` it is a motion command: refused with that
        reply, and never sent, once a stop-class request arrived after the request being answered (checked and sent
        in one hold of the core's lock, so it can never land after that stop)."""
        client, _rail, refused = self._board()
        if refused is not None:
            return refused, None
        with self._lock:
            if fenced_reply is not None and self._fenced():
                return fenced_reply, None
            pending = client.submit(name, fields)
        client.wait(pending, REQUEST_WAIT_S)
        if not pending.done:
            return Reply("busy"), pending
        return self._result_reply(pending.result), pending

    def op_energise(self, payload: bytes) -> Reply:
        asked = ipc.decode_op_fields("energise", payload)
        reply, _p = self._command("ENERGISE", {"stops": asked["stops"]}, fenced_reply=Reply("busy"))
        return reply

    def op_mode(self, payload: bytes) -> Reply:
        asked = ipc.decode_op_fields("mode", payload)
        if asked["value"] != G.MODE_SETPOINT:
            return Reply("bad_mode")                      # HOLD is answered on receipt, teleop only by teleop_on
        reply, _p = self._command("MODE", {"mode": asked["value"], "stops": asked["stops"]}, fenced_reply=Reply("busy"))
        return reply

    def op_clear_latch(self, payload: bytes) -> Reply:
        asked = ipc.decode_op_fields("clear_latch", payload)
        reply, _p = self._command("CLEAR_LATCH", {"mask": asked["value"], "stops": asked["stops"]})
        return reply

    def op_config(self, payload: bytes) -> Reply:
        fields = ipc.decode_op_fields("config", payload)
        names = {number: name for name, number in G.ENUMS["config_key"].items()}
        key = names.get(fields["key"])
        if key is None:
            return Reply("out_of_window")
        client, _rail, refused = self._board()
        if refused is not None:
            return refused
        result = client.config_tighten(key, fields["value"])
        if result.ok:
            old = self._config.get(key)
            if key == "collision_scope_add":
                self._config[key] = fields["value"] | (old or 0)
            else:
                self._config[key] = fields["value"] if old is None else min(old, fields["value"])
        return Reply(result.code, result.detail)

    def op_traj(self, payload: bytes) -> Reply:
        stops, flags, purpose, names, points = ipc.decode_traj(payload)
        if flags != 0:
            return Reply("out_of_window")                 # replace only (main spec §8.3, revision 9)
        purpose_name = _PURPOSE_NAME.get(purpose)
        if purpose_name is None:
            return Reply("out_of_window")
        client, rail, refused = self._board()
        if refused is not None:
            return refused
        by_ns, overtaken = self._clock.monotonic_ns() + int(REQUEST_WAIT_S * _NS_PER_S), True
        while overtaken:
            with self._lock:                              # never after a stop that arrived after it
                if self._fenced():
                    return Reply("ok", _SUPERSEDED_DETAIL)
                back, pending = self._taking_back, rail.submit(names, points, purpose=purpose_name, stops=stops)
            client.wait(pending, max(0.0, (by_ns - self._clock.monotonic_ns()) / _NS_PER_S))
            if not pending.done:
                return Reply("busy")
            code = pending.result.code
            with self._lock:                              # by our own HOLD, which took a late TELEOP back: nobody stopped the arm
                overtaken = code == "superseded" and self._taking_back is not back
        if code == "superseded":
            return Reply("ok", _SUPERSEDED_DETAIL)
        params = {"names": list(names)} if code == "unknown_joints" else self._refusal_params(code,
                                                                                               pending.result.detail)
        return Reply(code, pending.result.detail, params=params)

    def _follower_now(self, now_ns: int) -> tuple:
        """``(pose, age in s)`` of the newest whole STATE, or None twice."""
        with self._lock:
            state, taken_ns = self._state, self._state_ns
        return (None, None) if state is None else (state_q(state.fields), (now_ns - taken_ns) / _NS_PER_S)

    def op_teleop_prepare(self, payload: bytes) -> Reply:
        begun = self._clock.monotonic_ns()
        with self._lock:
            link = self._leader
        follower_q, follower_age = self._follower_now(begun)
        if link is None:
            return Reply("leader_absent", payload=ipc.encode_prepare(follower_q, None, follower_age, None, False,
                                                                     None))
        with self._lock:
            on, fenced = self.teleop_state == T.ON, self._fenced()
        if on:                                  # a PREPARE would hold the leader's bus the relay streams from
            return Reply("bad_mode", payload=ipc.encode_prepare(follower_q, None, follower_age, None, False, None))
        if fenced:                              # a stop arrived after it
            return Reply("busy", payload=ipc.encode_prepare(follower_q, None, follower_age, None, False, None))
        bound = self._bound()
        lost = None
        with self._leader_lock:
            try:
                asked = L.Questions(link.bus)
                verdict = L.fingerprint(link.bus, asked=asked)
                readings, times, last, beyond = [], [], None, 0
                if verdict.code == "ok":
                    due, period = self._clock.monotonic_ns(), int(T.PREPARE_PERIOD_S * _NS_PER_S)
                    for _ in range(T.PREPARE_READS):
                        wait = due - self._clock.monotonic_ns()
                        if wait > 0:
                            self._sleep(wait / _NS_PER_S)
                        last = asked.sample(self._clock)
                        # The leader's speed is judged by these: after one that was taken again the next keeps its distance.
                        due = max(due, last.request_mono_ns if last.request_mono_ns >= due + period else 0) + period
                        ticks = mapping.follower_ticks(last.ticks)
                        action = mapping.radians(ticks)
                        self._publish_leader(last, action)
                        if action is None:
                            verdict = L.unanswered("read_failed", L.without_answer(last),
                                                   spec.STS_REGISTERS["PRESENT_POSITION"][0])
                            break
                        beyond = beyond or T.beyond_margin_joint(ticks)
                        readings.append(action)
                        times.append((last.request_mono_ns / 1e9, last.arrival_mono_ns / 1e9))
            except OSError as exc:
                lost = exc
        if lost is not None:
            self._leader_lost(lost, link)
            return Reply("leader_absent", payload=ipc.encode_prepare(follower_q, None, follower_age, None, False,
                                                                     None))
        if verdict.code != "ok":
            return Reply(verdict.code, _codes.BY_NAME[verdict.fp_code].value if verdict.fp_code else 0,
                         ipc.encode_prepare(follower_q, None, follower_age, None, False, None),
                         self._leader_params(verdict))
        action = readings[-1]
        speed = T.leader_speed_rad_s(times, readings)
        now = self._clock.monotonic_ns()
        follower_q, follower_age = self._follower_now(now)
        prep = ipc.encode_prepare(follower_q, action, follower_age, (now - last.request_mono_ns) / _NS_PER_S, True,
                                  speed)
        joint = beyond or L.out_of_range_joint(action, bound)       # a reading past the margin, else the bound
        if beyond:                              # PREPARE → glide → PREPARE: a running PREPARED ends, as on the relay
            self._lose_out_of_range(beyond, now)
        if joint:
            return Reply("leader_out_of_range", joint, prep, {"joint": joint})
        with self._lock:
            if self._fenced():                  # a stop arrived during the reads: the PREPARE takes no effect
                return Reply("busy", payload=prep)
            self._prepared_at = begun
            self._latch_base = 0 if self._state_any is None else self._state_any.fields["latch_mask"]
            self._set_teleop(T.PREPARED, "ok")
        return Reply("ok", payload=prep)

    def op_teleop_on(self, payload: bytes) -> Reply:
        """PREPARED → ON, in three steps, each of them only while the leader is in step (``_in_step``, one rule): MODE TELEOP;
        the first setpoint with the same MODE again behind it; the next setpoint, with which the relay takes over.

        The first setpoint is held to the start's own bound (owner, 2026-12-24): between a judgement and what follows from it a
        program can stand still, and then the leader is somewhere else. The way to the board can stand still as well, where nobody
        here sees it: what queued up would come at once, and the board takes the newest of it. So only one setpoint is under way
        until the board has answered the MODE behind it: a board in TELEOP answers ``ok`` and does nothing, and what was sent
        before a command is known to it with that command (``kernel.c::take_down``). ``ok`` here means that the arm follows; else
        ``_take_back``.

        No step is taken once the app has given up (``REQUEST_WAIT_S`` after it can have asked): it told the student no, and an arm
        that follows then does what nobody asks for any more."""
        by_ns = self._req_ns + int(REQUEST_WAIT_S * _NS_PER_S)
        stops = ipc.decode_op_fields("teleop_on", payload)["stops"]

        def left_s() -> float:
            return max(0.0, (by_ns - self._clock.monotonic_ns()) / _NS_PER_S)
        with self._lock:
            gen, on = self._teleop_gen, self.teleop_state == T.ON and not self._fenced()
            if on:
                return Reply("ok")
        entered = False
        for step, between in ((self._ask_for_teleop, self.before_mode_teleop), (self._first_setpoint, None)):
            asked = self._in_step(gen, by_ns, functools.partial(step, stops=stops), between)
            if isinstance(asked, Reply):
                return self._take_back(asked, left_s()) if entered else asked
            client, pending = asked
            client.wait(pending, left_s())
            reply = self._result_reply(pending.result) if pending.done else Reply("busy")
            if reply.code != "ok":
                if entered:
                    return self._take_back(reply, left_s())
                self._gave_up = reply.code == "busy"      # unanswered: the board may hear of it later. A refusal: it never will
                return reply
            entered = True
        reply = self._in_step(gen, by_ns, self._begin_to_follow)
        return reply if reply.code == "ok" else self._take_back(reply, left_s())

    def _take_back(self, reply: Reply, left_s: float) -> Reply:
        """A start that is refused after the board entered TELEOP: the board is put back into HOLD, and ``reply`` waits until it
        is there, so the next request finds it as this one did. An engine's stop has already said what the board does. And should
        the board hear of the start only later, its STATE says so, and ``_on_board_state`` takes that TELEOP back."""
        with self._lock:
            self._gave_up, client, back = True, self._client, None
            if client is not None and not self._fenced():
                self._taking_back = back = client.submit("MODE", {"mode": G.MODE_HOLD})
        if back is not None:
            client.wait(back, left_s)
        return reply

    def _in_step(self, gen: int, by_ns: int, act, between=None):
        """``act(client, reading)``'s answer, in a lock hold in which the leader's reading and the follower's STATE are both
        fresh by their true age and every joint is within the bound; or the ``Reply`` that says why not. A PC that is slow for
        a moment is waited for, ``FRESH_WITHIN_S``; nothing begins after ``by_ns``, when the app listens no more. ``gen``: the
        teleop state the start began with; what changed it meanwhile (a latch, a lost link or leader, the engine's stop) is the
        answer."""
        fresh = int(T.FRESH_S * _NS_PER_S)
        patient_ns = min(self._clock.monotonic_ns() + int(T.FRESH_WITHIN_S * _NS_PER_S), by_ns)
        while True:
            now = self._clock.monotonic_ns()
            with self._lock:
                link, prepared, reading = self._leader, self._prepared_at, self._leader_reading
                state, state_ns = self._state, self._state_ns
                fenced, ended = self._fenced(), None if self._teleop_gen == gen else self._what_ended_it()
            if fenced:
                return Reply("busy")
            if ended is not None:
                return ended
            if link is None:
                return Reply("leader_absent")
            if prepared is None or now - prepared > int(T.PREPARE_MAX_AGE_S * _NS_PER_S):
                return Reply("teleop_prepare_stale")
            stale = None
            if state is None or now - state_ns > fresh:
                stale = "busy"
            elif reading is None or reading[1] is None or now - reading[0] > fresh:
                stale = "leader_lost"
            if stale is None:
                for j, (f, q) in enumerate(zip(follows_from(state.fields), reading[1])):
                    if abs(f - q) > self._bound():
                        return Reply("teleop_not_synced", j + 1)
                if between is not None:
                    between()
                with self._lock:
                    if self._fenced():
                        return Reply("busy")
                    if self._teleop_gen != gen:
                        return self._what_ended_it()
                    if self._client is None:
                        return Reply(self._follower_code)
                    sending_ns = self._clock.monotonic_ns()       # never ``now``: what is judged anew below still has its patience
                    if sending_ns >= by_ns:
                        return Reply("busy")
                    if sending_ns - min(state_ns, reading[0]) <= fresh:
                        return act(self._client, reading)
                stale = "busy"                            # it stood still between the judgement and here: judged anew
            if now >= patient_ns:
                return Reply(stale)
            self._sleep(T.PREPARE_PERIOD_S)

    def _ask_for_teleop(self, client, _reading, stops: int):
        """MODE TELEOP on its way (the lock is held): the board enters it and holds until a setpoint comes."""
        pending = client.submit("MODE", {"mode": G.MODE_TELEOP, "stops": stops})
        self._teleop_cmd_pending = self._on_cmd_id = pending.cmd_id
        self._gave_up = False                     # from here on a TELEOP is this start's; until here the one before it may come late
        return client, pending

    def _first_setpoint(self, client, reading, stops: int):
        """… and the same MODE again: its answer says that the setpoint has arrived (the lock is held)."""
        asked_ns, action, _ok_mask = reading
        self._ema.reset()
        return self._ask_for_teleop(client, reading, stops) if self._relay(client, action, asked_ns) else Reply("busy")

    def _begin_to_follow(self, client, reading) -> Reply:
        """The next setpoint, and ON (the lock is held); every later one is the relay's, and none of them is judged."""
        asked_ns, action, _ok_mask = reading
        if not self._relay(client, action, asked_ns):
            return Reply("busy")
        self._set_teleop(T.ON, "ok")
        return Reply("ok")

    def _what_ended_it(self) -> Reply:
        """What changed teleop while ``teleop_on`` waited (the lock is held): a loss is answered with its cause."""
        return Reply(self.teleop_code) if self.teleop_state == T.LOST else Reply("busy")

    def op_fw_info(self, payload: bytes) -> Reply:
        client, _rail, refused = self._board()
        if refused is not None:
            return refused
        session = client.session
        if session is None:
            return Reply("busy")
        return Reply("ok", payload=ipc.encode_hello_ack(session.hello_ack))

    # ── the firmware update (B10; dfu.py) ──────────────────────────────────
    def op_fw_update_begin(self, payload: bytes) -> Reply:
        """``detail`` 1: this build runs already. A board this app cannot speak to is opened for the update alone."""
        size, sha256, build = ipc.decode_fw_begin(payload)
        self._end_update()                                # one the engine left behind
        with self._lock:
            if self.teleop_state in T.RELAYING:
                return Reply("bad_mode")
            client, device, code = self._client, None, self._follower_code
        if client is None:
            found = self._open_for_update() if self._open_for_update is not None and code in dfu.UPDATE_ONLY_CODES else None
            if found is None:
                return Reply(code)
            client, device = found.client, found.device
        update = _Update(client, device, None if device is not None else self._state_any)
        update.updater = dfu.Updater(client, last_state=lambda: update.state, clock=self._clock,
                                     between=lambda: self._send_held(update))
        with self._lock:
            self._update = update
        return self._update_step(lambda u: u.begin(size, sha256, build), ends=lambda got: not got.ok or got.detail == 1)

    def op_fw_update_data(self, payload: bytes) -> Reply:
        offset, piece = ipc.decode_fw_data(payload)
        return self._update_step(lambda u: u.data(offset, piece), ends=lambda got: not got.ok)

    def op_fw_update_end(self, payload: bytes) -> Reply:
        return self._update_step(lambda u: u.end(), ends=lambda got: not got.ok)

    def op_fw_update_confirm(self, payload: bytes) -> Reply:
        return self._update_step(lambda u: u.finish(), ends=lambda got: True)

    def _update_step(self, step, ends) -> Reply:
        with self._lock:
            update = self._update
            if update is None:
                return Reply("dfu_state")
            update.busy = True
        got = dfu.Result("busy")
        try:
            got = step(update.updater)
        finally:
            with self._lock:
                update.busy = False
                update.touched_ns = self._clock.monotonic_ns()
            if ends(got):
                self._end_update()
        return Reply(got.code, got.detail, params=self._refusal_params(got.code, got.detail))

    def _send_held(self, update) -> None:
        """The stop-class commands that came while the board could not listen (an erase stops its UART for up to 0.4 s,
        longer than a STOP is sent again): now, and their answers waited for."""
        while True:
            with self._lock:
                if not update.held:
                    return
                req, command = update.held.pop(0)
                pending = update.client.submit(*command)
            update.client.wait(pending, REQUEST_WAIT_S)
            self._reply(req, self._result_reply(pending.result) if pending.done else Reply("busy"))

    def _end_update(self) -> None:
        """The board goes back to the core; one that was opened for its update is the follower now, if it can be."""
        with self._lock:
            update, self._update = self._update, None
        if update is None:
            return
        self._send_held(update)
        if update.device is None:
            return
        session = update.client.session
        if session is not None and not session.update_only:
            self.attach_follower(update.device, update.client)
        else:
            update.client.close()

    def op_read_state_ring(self, payload: bytes) -> Reply:
        """The board's last 10 s (FX-D4): two probes find the oldest snapshot held, then chunks from it on."""
        oldest = None
        for probe in (0, 0x8000):
            reply, pending = self._command("DIAG_STATE_RING", {"from_index": probe, "count": 1})
            if reply.code != "ok":
                return reply
            items = [f for name, f in pending.result.replies if name == "DIAG_STATE_RING_ITEM"]
            if items and (oldest is None or items[0]["board_us"] < oldest["board_us"]):
                oldest = items[0]
        out = []
        index = None if oldest is None else oldest["index"]
        while index is not None and len(out) < RING_ITEMS:
            reply, pending = self._command("DIAG_STATE_RING", {"from_index": index, "count": RING_CHUNK})
            if reply.code != "ok":
                return reply
            items = [f for name, f in pending.result.replies if name == "DIAG_STATE_RING_ITEM"]
            out.extend(items)
            index = None if len(items) < RING_CHUNK else (items[-1]["index"] + 1) & 0xFFFF
        return Reply("ok", payload=ipc.encode_ring(out[:RING_ITEMS]))

    def op_shutdown(self, payload: bytes) -> Reply:
        with self._lock:
            on = self.teleop_state == T.ON
            if self.teleop_state in T.RELAYING:
                self._set_teleop(T.OFF, "ok")
        if on:
            self._command("MODE", {"mode": G.MODE_HOLD})
        return Reply("ok", after=self._mark_shutdown)     # the process ends once this reply is on the pipe

    def _mark_shutdown(self) -> None:
        self._shutdown_due = True

    # ── the German sentence's parameters ───────────────────────────────────
    def _refusal_params(self, code: str, detail: int) -> Optional[dict]:
        """What ``texts_de.sentence(code, **params)`` needs for a board refusal (main spec §8.3)."""
        with self._lock:
            state_any, state = self._state_any, self._state
        client = self._client
        if code in ("edge", "wrongway", "band") and state_any is not None and (missed := detail & state_any.fields["missed_mask"]):
            # STATE goes on telling where a servo stood that did not answer: no number then, but that it does not
            return {"sentence": "read_after_energise" if code == "wrongway" else "read",
                    "missing": [sid for j, sid in enumerate(spec.SERVO_IDS) if missed & 1 << j]}
        if code in ("edge", "wrongway"):
            pos = None if state_any is None else state_any.fields["pos"]
            goal = None if state_any is None else state_any.fields["goal"]
            joints = [j for j in range(len(spec.SERVO_IDS)) if detail & (1 << j)]
            if pos is None:
                return None
            if code == "edge":
                return {"offenders": [[spec.SERVO_IDS[j], pos[j]] for j in joints]}
            return {"offenders": [[spec.SERVO_IDS[j], goal[j], pos[j], 0] for j in joints]}
        if code == "band" and detail and state_any is not None:
            j = next(j for j in range(len(spec.SERVO_IDS)) if detail & 1 << j)         # one at a time, as the start's look names them
            lo, hi = spec.WINDOWS[j]
            return {"sid": spec.SERVO_IDS[j], "present": state_any.fields["pos"][j], "lo_exp": lo, "hi_exp": hi}
        if code == "dfu_state" and detail:
            return {"silent": [sid for sid in spec.SERVO_IDS if detail & 1 << sid - 1]}
        if code == "read_after_energise":
            return {"missing": [spec.SERVO_IDS[j] for j in range(len(spec.SERVO_IDS)) if detail & (1 << j)]}
        if code == "read":
            missed = 0 if state_any is None else state_any.fields["missed_mask"]
            if not missed and state is not None and state is not state_any:
                missed = state_any.fields["missed_mask"]
            return {"missing": [spec.SERVO_IDS[j] for j in range(len(spec.SERVO_IDS)) if missed & (1 << j)]
                    or list(spec.SERVO_IDS)}
        if code == "provision_fault":
            session = None if client is None else client.session
            return probe_params(detail, None if session is None else session.hello_ack)
        return None

    @staticmethod
    def _leader_params(verdict) -> dict:
        if verdict.silent:                      # all of them: its supply or its USB cable; else one servo's cable
            return {"sentence": "leader_lost"} if len(verdict.silent) == len(L.LEADER_IDS) else {
                "sentence": "leader_silent", "sid": verdict.silent[0]}
        if verdict.code == "leader_fingerprint":
            if verdict.fp_code == "torque_limit_ram":
                return {"sentence": "torque_limit_ram", "sid": verdict.sid, "read": verdict.read}
            return {"sid": verdict.sid}
        return {}

    # ── shutdown ───────────────────────────────────────────────────────────
    def close(self) -> None:
        """Ports closed, no torque change (main spec §8.3 ``shutdown``)."""
        self.outbound.close()
        client, link = self._client, self._leader
        if client is not None:
            client.close()
        if link is not None:
            try:
                link.bus.close()
            except OSError:
                pass


class _Update:
    """The firmware update under way. ``device``: of a board opened for its update alone, else None."""

    def __init__(self, client, device, state):
        self.client, self.device = client, device
        self.updater = None
        self.state = state                  # the client's newest STATE
        self.busy = False                   # one of its requests is being answered
        self.touched_ns = 0
        self.held = []                      # (req, command) of the stop class, waiting for the chunk under way


def board_event_fields(received) -> dict:
    """``I_EVENT`` of a board EVENT (``source`` 1)."""
    f = received.fields
    return {"board_us": f["board_us"], "arrival_mono_ns": received.arrival_mono_ns, "code": f["code"],
            "source": G.ENUMS["event_source"]["board"], "joint_mask": f["joint_mask"], "cmd_id": f["cmd_id"],
            "data": list(f["data"])}


def state_q(fields) -> list:
    """A STATE's measured pose in radians, follower joint order."""
    return [convert.tick_to_rad(t, s) for t, s in zip(fields["pos"], convert.JOINT_SIGNS)]


def follows_from(fields) -> list:
    """What a start of the teleoperation holds the leader against: where each joint stands, and of the claw, the last one, where it is
    told to be. An object between its fingers holds it off that goal, and the goal is what squeezes it: by the claw's reading no start
    got past an object, and a leader that opens would be followed with a jump (``D-20261224-first-step-of-a-teleop-start``)."""
    return [*state_q(fields)[:-1], convert.tick_to_rad(fields["goal"][-1], convert.JOINT_SIGNS[-1])]


def follower_fields(received) -> dict:
    """``I_FOLLOWER`` of a whole STATE (main spec §8.3 ``FollowerSample``)."""
    f = received.fields
    signs = convert.JOINT_SIGNS
    return {"board_us": f["board_us"], "arrival_mono_ns": received.arrival_mono_ns, "boot_id": received.boot_id,
            "cycle": f["cycle"], "kernel_state": f["kernel_state"], "mode": f["mode"], "torque_mask": f["torque_mask"],
            "latch_mask": f["latch_mask"], "stops": f["stops"], "flags": f["flags"], "missed_mask": 0, "last_cmd_id": f["last_cmd_id"],
            "queue_free": f["queue_free"], "q": state_q(f),
            "dq": [v * spec.RAD_PER_TICK * s for v, s in zip(f["vel"], signs)],
            "load_frac": [ld / 1000.0 * s for ld, s in zip(f["load"], signs)],
            "goal_tick": list(f["goal"]), "goal_q": [convert.tick_to_rad(t, s) for t, s in zip(f["goal"], signs)],
            "status": list(f["status"])}


def probe_params(probe_code: int, hello_ack: Optional[dict]) -> dict:
    """The sentence of a probe sub-code with its servo's fingerprint fields (main spec §8.12 (g)); ``fp_read`` is
    the RAW register word, sign-magnitude decoded for a position."""
    name = _CODE_NAME.get(probe_code)
    params = {"probe_code": name} if name and name != "ok" else {}
    if hello_ack is None or not params:
        return params
    servos = hello_ack.get("servos", [])
    bad = [s for s in servos if s.get("fp_code") == probe_code]
    first = bad[0] if bad else None
    sid = None if first is None else first["id"]
    if name == "missing":
        params["missing"] = [s["id"] for s in servos if not s.get("present")]
    elif name == "model":
        params["wrong"] = [[s["id"], s["model"]] for s in bad]
    elif name in ("read_failed", "phase"):
        params["sid"] = sid
    elif name == "mode" and first is not None:
        params.update(sid=sid, mode=first["fp_read"])
    elif name == "window" and first is not None:
        index = list(spec.SERVO_IDS).index(sid) if sid in spec.SERVO_IDS else 0
        lo_exp, hi_exp = spec.WINDOWS[index]
        lo = first["fp_read"] if first["fp_register"] == 9 else lo_exp
        hi = first["fp_read"] if first["fp_register"] == 11 else hi_exp
        params.update(sid=sid, lo=lo, hi=hi, lo_exp=lo_exp, hi_exp=hi_exp)
    elif name == "band" and first is not None:
        index = list(spec.SERVO_IDS).index(sid) if sid in spec.SERVO_IDS else 0
        lo_exp, hi_exp = spec.WINDOWS[index]
        raw = first["fp_read"]
        present = -(raw & 0x7FFF) if raw & 0x8000 else raw
        params.update(sid=sid, present=present, lo_exp=lo_exp, hi_exp=hi_exp)
    elif name == "edge_at_boot":
        params["offenders"] = [[s["id"], s["fp_read"]] for s in bad]
    elif name in ("max_torque", "protection_current", "overload_torque", "return_delay", "response_level") \
            and first is not None:
        params.update(sid=sid, reg=first["fp_register"], read=first["fp_read"], expected=first["fp_expected"])
    elif name == "extra_ids_present":
        seen = hello_ack.get("seen_ids", 0)
        params["ids"] = [sid for sid in range(1, 33) if seen >> sid - 1 & 1 and sid not in spec.SERVO_IDS]     # bit n-1: id n
    return params
