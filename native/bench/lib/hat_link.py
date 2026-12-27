# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The bench's link to the HAT (A) firmware, and its record writer (spec B, B03; bench only).

``open_port`` opens a COM port with the arm link's own open (``edubotics_armlink.transport.open_serial``,
appendix protocol §4.2): exclusive, DTR and RTS deasserted BEFORE ``open()``, so the HAT's auto-program
circuit pulls neither EN nor IO0; ``deasserted=False`` keeps pyserial's defaults, which bench B3 measures
against it. ``en_pulse`` is the transport's EN pulse. ``HatLink`` speaks the board protocol frame by frame
over any pyserial-like object: PROBE, HELLO (host kind 3, bench), a command and its answer. It is not the
arm link's board client, by design: B1 reads the DIAG_RESULT that follows its ACK (the client keeps no
frame after the ACK), S13c times bare round trips (the client's queue and lock would add to them) and B3
decides the EN pulse between PROBE rounds itself. ``write_record`` stores a run under
``native/bench/records/<phase>/<record_id>/`` through B02's ``lib/record.py``, which validates it against the
bench-record schema (appendix proofs §1.1) before anything is written.

pyserial (``pip install pyserial``) is imported only when a port opens; the protocol codec and the
transport are the repository's own ``native/protocol/edubotics_boardproto`` and
``native/armlink/edubotics_armlink`` (stdlib only).
"""

from __future__ import annotations

import contextlib
import os
import random
import sys
import time

NATIVE = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
for _p in (os.path.join(NATIVE, "protocol"), os.path.join(NATIVE, "armlink")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from edubotics_armlink import transport  # noqa: E402
from edubotics_boardproto import NAMES_STOPS, SCHEMA_HASH, codes, frame, pack, unpack  # noqa: E402

from . import bench_bus, keyboard, record  # noqa: E402

LINK_BAUD = transport.LINK_BAUD
HOST_KIND_BENCH = 3
VARIANT_NAMES = {1: "prod", 2: "bench", 3: "diag"}
CODE_NAMES = {c.value: c.name for c in codes.CODES}


def open_port(port: str, *, deasserted: bool = True, timeout: float = 0.05):
    """An open pyserial port at 2 Mbaud. ``deasserted``: the arm link's open (exclusive, DTR and RTS low
    before it opens); otherwise pyserial's defaults, as a program that knows nothing of the HAT opens it."""
    if deasserted:
        ser = transport.open_serial(port, LINK_BAUD).port
    else:
        import serial  # noqa: PLC0415 - the bench scripts' one third-party dependency

        transport.keep_the_last_error()              # that program would not either, but its answers are read here
        ser = serial.Serial()
        ser.port = port
        ser.baudrate = LINK_BAUD
        ser.open()
    ser.timeout = timeout
    return ser


def en_pulse(ser):
    """The arm link's one EN pulse (RTS asserted 100 ms with DTR deasserted): the ESP32 restarts and boots
    normally, which also leaves a ROM download mode a foreign program's DTR/RTS sequence may have entered."""
    transport.Transport(ser).en_pulse()


class NoAnswer(RuntimeError):
    """The board says nothing, or refuses to talk."""


class HatLink:
    """The board protocol over a pyserial-like object (read/write/timeout)."""

    def __init__(self, ser, clock=time.monotonic):
        self.ser = ser
        self.clock = clock
        self.decoder = frame.StreamDecoder()
        self.pending = []
        self.seq = 0
        self.flushed = False
        self.nonce = 0
        self.stops = 0                   # by the newest STATE that was read

    def send(self, name, fields=None):
        """Writes one frame (the first after opening carries the flush byte); the write's clock time."""
        return self.send_together((name, fields))

    def send_together(self, *messages):
        """Several frames in one write, so that nothing of this computer comes between them. A command that has to name the board's
        stops goes by the newest STATE this program has read, unless it names them itself."""
        data = b""
        for name, fields in messages:
            fields = dict(fields or {})
            if name in NAMES_STOPS:
                fields.setdefault("stops", self.stops)
            packet = pack(name, fields, self.seq & 0xFFFF)
            self.seq += 1
            data += frame.encode_wire(packet) if not self.flushed else frame.encode_frame(packet)
            self.flushed = True
        stamp = self.clock()
        self.ser.write(data)
        return stamp

    def _pump(self):
        chunk = self.ser.read(max(1, getattr(self.ser, "in_waiting", 0) or 1))
        if not chunk:
            return
        now = self.clock()
        for packet in self.decoder.feed(chunk):
            try:
                name, fields = unpack(packet)
            except ValueError:
                continue
            if name == "STATE":
                self.stops = fields["stops"]
            self.pending.append((name, fields, now))

    def wait(self, accept, timeout):
        """The first (name, fields, arrival time) for which accept(name, fields) holds, or None."""
        end = self.clock() + timeout
        while True:
            for i, (name, fields, at) in enumerate(self.pending):
                if accept(name, fields):
                    del self.pending[i]
                    return name, fields, at
            if self.clock() >= end:
                return None
            self._pump()

    def drain(self):
        self.pending.clear()

    def probe(self, attempts=3, spread=1.0):
        """PROBE until PROBE_ACK: attempts spread over ``spread`` seconds; the fields, or None."""
        for _ in range(attempts):
            self.send("PROBE")
            got = self.wait(lambda n, f: n == "PROBE_ACK", spread / attempts)
            if got:
                return got[1]
        return None

    def hello(self, timeout=1.0):
        """HELLO as a bench host at protocol 1; the HELLO_ACK fields (raises when none comes)."""
        self.nonce = random.randrange(1, 1 << 32)
        self.send("HELLO", {"proto": 1, "host_kind": HOST_KIND_BENCH, "session_nonce": self.nonce})
        got = self.wait(lambda n, f: n == "HELLO_ACK" and f["session_nonce"] == self.nonce, timeout)
        if got is None:
            raise NoAnswer("the board did not answer HELLO")
        self.stops = 0                   # what lay in the port before is of the time before, and perhaps of another start
        ack = got[1]
        if not ack["proto_accepted"]:
            raise NoAnswer(f"HELLO refused: {CODE_NAMES.get(ack['refuse_code'], ack['refuse_code'])}")
        if bytes(ack["schema_hash"]) != SCHEMA_HASH:
            raise NoAnswer("the firmware speaks another protocol schema than this checkout (schema_mismatch)")
        if ack["torque_mask"]:
            bench_bus.POWER.stands()
        return ack

    def ack_for(self, cmd_id, timeout):
        got = self.wait(lambda n, f: n == "ACK" and f["cmd_id"] == cmd_id, timeout)
        return None if got is None else got[1]


def describe_hello(ack):
    """One line for the operator: variant, build, the probe's verdict."""
    variant = VARIANT_NAMES.get(ack["variant"], ack["variant"])
    present = "".join("1" if s["present"] else "." for s in ack["servos"])
    return (f"firmware {ack['fw_version']} ({variant}, build {ack['build_number']}), probe "
            f"{CODE_NAMES.get(ack['probe_code'], ack['probe_code'])}, kernel state {ack['kernel_state']}, "
            f"servos {present}, seen ids 0x{ack['seen_ids']:04x}, boot_id {ack['boot_id']:08x}")


write_record = record.write_record   # validated against the bench-record schema before it is written
utc_now = record.utc_now


def firmware_of(ack, image_sha256=""):
    return {"variant": VARIANT_NAMES.get(ack["variant"], str(ack["variant"])), "build_number": ack["build_number"],
            "sha256": image_sha256}


NOBODY = ("The board answers, but not one servo answers the board. That is a question to you, and no result:\n  Is the 12 V on? Is the arm's servo cable in the "
          "HAT's servo plug? Does SW1 stand in the ESP32 position (only beside a limp arm)?\nPut right what is not. If all of it is right: Ctrl+C, the 12 V off, "
          "call the build session. Type again and Enter to look once more: ")
LOOKS_AGAIN_S = 1.5              # the board probes its servos again every second while they do not answer


CYCLE_US = 10_000
LOOK_S = 0.5                     # a HEALTH comes ten times a second and holds what each servo said in the 60 ms before it


def torque_said(board_us, servos, since_us):
    """``bench_bus.Seen`` from one HEALTH: what each servo answered after ``since_us``, both times the board's own (this computer may have slept). The
    mask in STATE is the board's word about itself, and it is what is being judged here."""
    fresh = {sid: s["torque_enable"] for sid, s in enumerate(servos, 1) if board_us - s["age_cycles"] * CYCLE_US >= since_us}
    return bench_bus.Seen(tuple(sid for sid, on in fresh.items() if on), tuple(sid for sid in range(1, len(servos) + 1) if sid not in fresh))


def seen(link):
    """What the servos say of their torque now, through the board; None when it does not tell (no session yet, the cable out)."""
    if not link.nonce or link.probe(attempts=1, spread=LOOK_S) is None:
        return None
    link.drain()                         # what lay in the buffer is older than the answer to the PROBE
    since = link.wait(lambda name, _fields: name in ("STATE", "HEALTH"), LOOK_S)
    end, found = link.clock() + LOOK_S, None
    while since is not None and (found is None or found.silent):
        got = link.wait(lambda name, _fields: name == "HEALTH", end - link.clock())
        if got is None:
            break
        found = torque_said(got[1]["board_us"], got[1]["servos"], since[1]["board_us"])
    return found


@contextlib.contextmanager
def opened(ser):
    """A ``HatLink`` on the open port for a program that moves nothing. Before it closes the servos are looked at once more (``bench_bus.Power.look``)."""
    link = HatLink(ser)
    try:
        yield link
    finally:
        try:
            last = seen(link)
        except OSError:
            last = None
        finally:
            ser.close()
        bench_bus.POWER.look(last, bench_bus.STANDS.format(bench_bus.named(last.on if last else ())), bench_bus.capitals)


UNTOLD = ("Servo(s) {} do not say whether they have torque. That is a question to you, and no result:\n  Is the 12 V on? Is every servo cable in? Does SW1 stand in the "
          "ESP32 position (only beside a limp arm)?\nUntil they answer take the arm for one that holds: a hand under the forearm. If all of it is right: Ctrl+C, the 12 V "
          "off, call the build session. Type again and Enter to look once more: ")


def limp_first(look, ask, hands=True):
    """The arm limp before his hands move it: ``look()`` until every servo says that its torque is off, asked about and never judged. Without
    ``hands``, before a program that sends the board no heartbeat: after five minutes without one the board lets the arm fall, and nobody would
    have said so. There a servo that says nothing is none that holds."""
    held = False
    while (found := look() or bench_bus.Seen((), bench_bus.ARM_IDS)).on or hands and not found.limp:
        if found.on:
            held = True
            bench_bus.POWER.stands()
        keyboard.go(ask, bench_bus.NOT_LIMP.format(bench_bus.named(found.on)) if found.on else UNTOLD.format(bench_bus.named(found.silent)))
    if held:
        bench_bus.POWER.start(bench_bus.POWER.supply)        # he has laid it down since


def powered(ack, hello, ask, sleep=time.sleep):
    """``ack``, or the HELLO_ACK of ``hello()`` once a servo answers the board: silence is asked about and never judged."""
    while ack["probe_code"] == codes.PROBE_ALL_SILENT:
        keyboard.go(ask, NOBODY)
        sleep(LOOKS_AGAIN_S)
        ack = hello()
    return ack


def image_words(ack):
    """What the board itself says it runs, for a record's parameters: the image's version, and the commit it was built from. The version
    of a rebuilt image is the same; the commit is not."""
    return {"image": ack["fw_version"], "git_sha": bytes(ack["git_sha"]).hex()}


def rig_from(args, ack=None):
    return record.rig(args, board=f"hat_a:{ack['mac'].hex(':')}" if ack else "hat_a")


def add_rig_arguments(parser):
    """The rig fields of the record (appendix proofs §1.1) and the flashed image's hash."""
    record.add_rig_arguments(parser)
    parser.add_argument("--image-sha256", default="",
                        help="sha256 of the flashed app (build/<variant>/BUILD-MANIFEST.json)")
