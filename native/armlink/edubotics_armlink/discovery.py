# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Which COM port is the follower's board and which the leader's adapter (spec B, B13; appendix protocol
§4.2; FX-E6, owner R6).

**Candidates** are the USB serial ports whose VID:PID is in ``ARMLINK_USB_IDS`` (the HAT's CH343P and the
plain adapters share ``1A86:55D3``). Each is opened the transport's way (DTR and RTS deasserted before the
port opens) and asked, in this order (owner decision D3, review finding AL-6):

1. **at 1 000 000 baud**: Feetech PING of ids 11–16 and 1–6 (20 ms each, so a quarter of a second on a
   port that answers none). All of 11–16 with an accepted leader model is a leader adapter; some of them, a
   leader missing servos (``leader_fingerprint``); any of 1–6, a follower's servos on a plain port. A port
   that answered a PING is a Feetech bus: it is never PROBEd and never pulsed.
2. else **at 2 000 000 baud**: PROBE; a PROBE_ACK within 150 ms is a board. Otherwise PROBE again — three
   attempts spread over 1.0 s, so a board that has just reset (ROM, bootloader, its boot probe) still
   answers. Still silent: **one EN pulse** (the board resets and boots normally, leaving any ROM download
   mode another program's DTR/RTS may have entered) and PROBE every 150 ms for 1.5 s more. A board then
   gets a session through B13a's board client (HELLO: version, ``schema_hash``).
3. else the port is **silent** (FX-E6): a CH343 that answers neither — most often the cable in the HAT's
   second (servo) USB-C socket.

**The leader link** carries the read-only ``LeaderBus`` alone, which holds the port: nothing discovery hands
out can write to a leader (owner decision D2, review finding AL-5).

**Verdicts.** No board → ``unconverted_follower`` when a plain port carries ids 1–6, else ``port_busy`` when
a candidate is held by another program, else ``port_silent`` when one answered nothing, else
``no_board``. Two boards → ``multiple_followers``. One board: its HELLO refusal (``schema_mismatch``,
``app_too_old``, ``firmware_too_old``); ``bench_firmware`` for a variant other than ``prod`` without
``bench``; ``board_bus_silent`` for a board whose probe found no servo — unless a plain port carries
ids 1–6, which is the HAT with SW1 still in its set-up position, the servo socket reaching the bus
(``unconverted_follower``, P49); ``leader_on_follower_bus`` when the leader's ids answer on the board's bus.
The leader: when ids 1–6 answer on a plain port while the board's own bus answers, ``follower_on_leader_port`` (cables
swapped), or ``multiple_followers`` when the board's own six are all there and no leader is among them: a second arm. Else the adapter (``ok``), a partial leader (``leader_fingerprint``) or none:
**no leader is not an error** (owner R6) — ``leader_absent``, and ``LeaderScan`` re-runs step 1 every
2.0 s on the candidates the arm link does not own (event ``leader_ok`` when one appears, ``leader_lost``
when the owner reports it gone).

Everything waits on the injected clock; the port list and the opener are injectable (``World`` of
``edubotics_devboard`` in tests), pyserial is imported only by the defaults.
"""

from __future__ import annotations

import logging
from typing import Callable, NamedTuple, Optional

from edubotics_boardproto import _generated as G
from edubotics_boardproto import arm_spec_gen as spec
from edubotics_boardproto import codes as _codes
from edubotics_boardproto import frame, pack, unpack

from . import board_client as bc
from . import clock as _clock
from . import leader_bus as lb
from .leader import Questions
from .transport import FEETECH_BAUD, LINK_BAUD, PortBusy, open_serial

log = logging.getLogger("edubotics_armlink.discovery")

ARMLINK_USB_IDS = ((0x1A86, 0x55D3),)    # CH343: the HAT's U2 and the plain adapters (B9/S13 may add)
PROBE_ATTEMPTS = 3
PROBE_SPREAD_S = 1.0                     # the three attempts at 0, 0.5 and 1.0 s
PROBE_ANSWER_S = 0.15                    # a PROBE_ACK comes within 150 ms
AFTER_PULSE_S = 1.5                      # PROBE for this long after the EN pulse …
AFTER_PULSE_RETRY_S = 0.15               # … every 150 ms
LEADER_RESCAN_S = 2.0                    # owner R6
LEADER_IDS = spec.LEADER_SERVO_IDS
FOLLOWER_IDS = spec.SERVO_IDS
REG_MODEL = spec.STS_REGISTERS["MODEL_NUMBER"][0]
_NS_PER_S = 1_000_000_000


class PortVerdict(NamedTuple):
    """What one candidate turned out to be: ``board``, ``board_refused`` (``detail`` = the code),
    ``leader``, ``leader_partial``, ``follower_ids``, ``silent``, ``busy`` or ``error``."""
    device: str
    kind: str
    detail: str = ""


class FollowerLink(NamedTuple):
    device: str
    client: bc.BoardClient
    hello_ack: dict


class LeaderLink(NamedTuple):
    device: str
    bus: lb.LeaderBus                    # the read-only bus, the port's only holder (``bus.close()``)


class DiscoveryResult(NamedTuple):
    follower_code: str                   # "ok" or the follower's verdict code
    leader_code: str                     # "ok", "leader_absent", "leader_fingerprint", "follower_on_leader_port"
    follower: Optional[FollowerLink]     # kept open whenever a board was found and kept (see ``discover``)
    leader: Optional[LeaderLink]
    ports: tuple
    leader_missing: tuple = ()           # the servos that do not answer of a leader found in part


def list_usb_ports():
    """The machine's serial ports as pyserial lists them (``device``, ``vid``, ``pid``)."""
    from serial.tools import list_ports  # noqa: PLC0415 - a real machine only

    return list_ports.comports()


def candidates(ports) -> list:
    """The devices of ``ports`` whose VID:PID the arm link knows, in listing order."""
    return [p.device for p in ports if (p.vid, p.pid) in ARMLINK_USB_IDS]


# ── step 1: a Feetech bus ────────────────────────────────────────────────────
class Feetech(NamedTuple):
    """``missing``: the servos of a leader found in part that do not answer; none when all do and one is no leader's."""
    kind: str
    missing: tuple = ()


def scan_feetech(bus) -> Feetech:
    """PING ids 11–16 and 1–6 on ``bus`` (a port opened at 1 Mbaud): ``leader``, ``leader_partial``,
    ``follower_ids`` or ``silent``. One answer that comes late makes no leader a partial one (``Questions``)."""
    asked = Questions(bus)
    leader_seen = asked.there(LEADER_IDS, scan=True)
    leader_ok = [sid for sid in leader_seen if asked.read_u16(sid, REG_MODEL) in spec.LEADER_ACCEPTED_MODELS]
    follower_seen = sum(1 for sid in FOLLOWER_IDS if bus.ping(sid))
    if follower_seen:
        return Feetech("follower_ids")
    if len(leader_ok) == len(LEADER_IDS):
        return Feetech("leader")
    if leader_seen:
        return Feetech("leader_partial", tuple(sid for sid in LEADER_IDS if sid not in leader_seen))
    return Feetech("silent")


# ── step 2: a board ──────────────────────────────────────────────────────────
def _listen_for_probe_ack(transport, decoder, clock, until_ns) -> Optional[dict]:
    while True:
        data, _arrival = transport.read_chunk()
        for event in decoder.feed_events(data):
            if event.kind != "frame":
                continue
            try:
                name, fields = unpack(event.packet)
            except G.MessageError:
                continue
            if name == "PROBE_ACK":
                return fields
        if clock.monotonic_ns() >= until_ns:
            return None


def probe_board(transport, clock) -> Optional[dict]:
    """PROBE at 2 Mbaud three times over 1.0 s, then one EN pulse and PROBE every 150 ms for 1.5 s: the
    PROBE_ACK fields, or None when the port answered nothing (appendix protocol §4.2)."""
    transport.set_baudrate(LINK_BAUD)
    decoder = frame.StreamDecoder()
    probe = frame.encode_frame(pack("PROBE", {}))
    start = clock.monotonic_ns()
    spacing = int(PROBE_SPREAD_S * _NS_PER_S) // (PROBE_ATTEMPTS - 1)
    for attempt in range(PROBE_ATTEMPTS):
        transport.write(frame.FLUSH + probe)
        last = attempt == PROBE_ATTEMPTS - 1
        until = start + (attempt * spacing + int(PROBE_ANSWER_S * _NS_PER_S) if last else (attempt + 1) * spacing)
        ack = _listen_for_probe_ack(transport, decoder, clock, until)
        if ack is not None:
            return ack
    transport.en_pulse()
    end = clock.monotonic_ns() + int(AFTER_PULSE_S * _NS_PER_S)
    while clock.monotonic_ns() < end:
        transport.write(frame.FLUSH + probe)
        until = min(end, clock.monotonic_ns() + int(AFTER_PULSE_RETRY_S * _NS_PER_S))
        ack = _listen_for_probe_ack(transport, decoder, clock, until)
        if ack is not None:
            return ack
    return None


# ── one discovery ────────────────────────────────────────────────────────────
class _Found(NamedTuple):
    verdict: PortVerdict
    bus: Optional[lb.LeaderBus] = None   # a leader's
    client: Optional[bc.BoardClient] = None
    hello_ack: Optional[dict] = None
    missing: tuple = ()                  # of a leader found in part


def _classify(device, opener, clock, client_factory) -> _Found:
    try:
        transport = opener(device, FEETECH_BAUD)
    except PortBusy:
        return _Found(PortVerdict(device, "busy"))
    except OSError as exc:
        log.warning("%s could not be opened: %s", device, exc)
        return _Found(PortVerdict(device, "error", type(exc).__name__))
    try:
        return _ask(device, transport, clock, client_factory)
    except OSError as exc:
        log.warning("%s went while it was asked who it is: %s", device, exc)
        let_go(transport)
        return _Found(PortVerdict(device, "error", type(exc).__name__))


def let_go(port) -> None:
    """Close a port that has failed; whatever its driver says to that changes nothing."""
    try:
        port.close()
    except OSError:
        pass


def _ask(device, transport, clock, client_factory) -> _Found:
    bus = lb.LeaderBus(transport, clock=clock)
    kind, missing = scan_feetech(bus)
    if kind == "leader":
        return _Found(PortVerdict(device, kind), bus)
    if kind == "silent" and probe_board(transport, clock) is not None:
        client = client_factory(transport)
        result = client.connect()
        if result.code != "ok":
            client.close()
            return _Found(PortVerdict(device, "board_refused", result.code))
        return _Found(PortVerdict(device, "board"), client=client, hello_ack=result.hello_ack)
    bus.close()
    return _Found(PortVerdict(device, kind), missing=missing)


def discover(*, ports: Optional[Callable] = None, opener: Optional[Callable] = None, clock=_clock.SYSTEM,
             bench: bool = False, client_factory: Optional[Callable] = None, skip=()) -> DiscoveryResult:
    """Find the follower's board and the leader's adapter (see the module docstring). ``ports()`` lists the
    machine's serial ports, ``opener(device, baudrate)`` opens one as a ``Transport``; ``client_factory``
    builds the board client on a board's transport. The kept board (a session, also when its bus is silent
    or carries the leader: the board re-probes and heals) and the kept leader stay open; every other port
    is closed. ``skip`` names devices the arm link already holds (the leader's, at a follower re-discovery,
    B14): they are never opened."""
    ports = ports or list_usb_ports
    opener = opener or (lambda device, baudrate: open_serial(device, baudrate, clock))
    client_factory = client_factory or (lambda transport: bc.BoardClient(transport, clock=clock))
    skip = set(skip)
    found = [_classify(device, opener, clock, client_factory) for device in candidates(ports())
             if device not in skip]
    kinds = [f.verdict.kind for f in found]
    boards = [f for f in found if f.verdict.kind in ("board", "board_refused")]
    leaders = [f for f in found if f.verdict.kind == "leader"]
    follower_ids = "follower_ids" in kinds
    follower, follower_code, board_bus_answers = None, "ok", False

    if not boards:
        follower_code = ("unconverted_follower" if follower_ids else "port_busy" if "busy" in kinds
                         else "port_silent" if "silent" in kinds else "no_board")
    elif len(boards) > 1:
        follower_code = "multiple_followers"
    elif boards[0].verdict.kind == "board_refused":
        follower_code = boards[0].verdict.detail
    else:
        board = boards[0]
        probe_code = board.hello_ack["probe_code"]
        board_bus_answers = probe_code != _codes.PROBE_ALL_SILENT
        if board.hello_ack["variant"] != G.VARIANT_PROD and not bench:
            follower_code = "bench_firmware"
        elif not board_bus_answers:
            follower_code = "unconverted_follower" if follower_ids else "board_bus_silent"
        elif probe_code == _codes.PROBE_LEADER_IDS_PRESENT:
            follower_code = "leader_on_follower_bus"
        if follower_code != "bench_firmware":
            follower = FollowerLink(board.verdict.device, board.client, board.hello_ack)
    for board in boards:
        if board.client is not None and (follower is None or board.client is not follower.client):
            board.client.close()

    leader = None
    if follower_ids and board_bus_answers:
        leader_code = "multiple_followers" if _has_its_own_six(boards[0].hello_ack) else "follower_on_leader_port"
    elif leaders:
        leader_code = "ok"
        leader = LeaderLink(leaders[0].verdict.device, leaders[0].bus)
    else:
        leader_code = "leader_fingerprint" if "leader_partial" in kinds else "leader_absent"
    for extra in leaders[1 if leader is not None else 0:]:
        extra.bus.close()
    missing = next((f.missing for f in found if f.missing), ()) if leader_code == "leader_fingerprint" else ()
    return DiscoveryResult(follower_code, leader_code, follower, leader, tuple(f.verdict for f in found), missing)


def open_for_update(device: str, *, opener: Optional[Callable] = None, clock=_clock.SYSTEM,
                    client_factory: Optional[Callable] = None) -> Optional[FollowerLink]:
    """The board on ``device``, which discovery refused as one this app cannot speak to, in an update-only session
    (FX-A2); None when it does not answer any more."""
    opener = opener or (lambda name, baudrate: open_serial(name, baudrate, clock))
    client_factory = client_factory or (lambda transport: bc.BoardClient(transport, clock=clock))
    try:
        client = client_factory(opener(device, LINK_BAUD))
    except OSError as exc:
        log.warning("%s could not be opened for the update: %s", device, exc)
        return None
    result = client.connect(update_only=True)
    if result.code != "ok":
        log.warning("%s takes no update-only session: %s", device, result.code)
        client.close()
        return None
    return FollowerLink(device, client, result.hello_ack)


def _has_its_own_six(hello_ack) -> bool:
    """Whether the follower's servos hang on their board, and no leader's: then nothing is swapped."""
    return hello_ack["probe_code"] != _codes.PROBE_LEADER_IDS_PRESENT and all(
        hello_ack["seen_ids"] >> sid - 1 & 1 for sid in FOLLOWER_IDS)


# ── the leader re-scan (owner R6) ────────────────────────────────────────────
class LeaderScan:
    """While no leader is found: every ``LEADER_RESCAN_S`` (at the first ``poll`` at once), step 1 on every
    candidate the arm link does not own. ``on_event(code)`` hears ``leader_ok`` when one appears and
    ``leader_lost`` when ``lost()`` reports it gone. ``missing``: the servos that did not answer of a leader the last
    scan found in part, a loose cable for the most part; the app is told of them."""

    def __init__(self, *, owned: Callable, ports: Optional[Callable] = None, opener: Optional[Callable] = None,
                 clock=_clock.SYSTEM, on_event: Optional[Callable] = None, leader: Optional[LeaderLink] = None, missing: tuple = ()):
        self._owned = owned
        self._ports = ports or list_usb_ports
        self._opener = opener or (lambda device, baudrate: open_serial(device, baudrate, clock))
        self._clock = clock
        self._on_event = on_event or (lambda code: None)
        self._next_ns = None
        self.leader = leader
        self.missing = missing

    def poll(self) -> Optional[LeaderLink]:
        """Scan if one is due; the leader found now, else None."""
        if self.leader is not None:
            return None
        now = self._clock.monotonic_ns()
        if self._next_ns is not None and now < self._next_ns:
            return None
        self._next_ns = now + int(LEADER_RESCAN_S * _NS_PER_S)
        owned, missing = set(self._owned()), ()
        for device in candidates(self._ports()):
            if device in owned:
                continue
            try:
                bus = lb.LeaderBus(self._opener(device, FEETECH_BAUD), clock=self._clock)
            except OSError:
                continue
            try:
                kind, missing_here = scan_feetech(bus)
            except OSError as exc:
                log.warning("%s went while it was asked for a leader: %s", device, exc)
                kind, missing_here = "error", ()
            if kind == "leader":
                self.leader, self.missing = LeaderLink(device, bus), ()
                self._on_event("leader_ok")
                return self.leader
            missing = missing or missing_here
            let_go(bus)
        self.missing = missing
        return None

    def lost(self) -> None:
        """The owner saw the leader go (its port failed): forget it, say so, scan again at the next poll."""
        if self.leader is not None:
            let_go(self.leader.bus)
        self.leader = None
        self._next_ns = None
        self._on_event("leader_lost")
