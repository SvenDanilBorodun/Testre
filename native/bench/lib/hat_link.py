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
``native/bench/records/<phase>/<record_id>/`` in the shape of appendix proofs §1.1 (B02's
``lib/record.py`` adds the schema check later).

pyserial (``pip install pyserial``) is imported only when a port opens; the protocol codec and the
transport are the repository's own ``native/protocol/edubotics_boardproto`` and
``native/armlink/edubotics_armlink`` (stdlib only).
"""

from __future__ import annotations

import csv
import datetime
import gzip
import hashlib
import io
import json
import os
import random
import subprocess
import sys
import time

BENCH = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
NATIVE = os.path.dirname(BENCH)
REPO = os.path.dirname(NATIVE)
for _p in (os.path.join(NATIVE, "protocol"), os.path.join(NATIVE, "armlink")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from edubotics_armlink import transport  # noqa: E402
from edubotics_boardproto import SCHEMA_HASH, codes, frame, pack, unpack  # noqa: E402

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

    def send(self, name, fields=None):
        """Writes one frame (the first after opening carries the flush byte); the write's clock time."""
        packet = pack(name, fields or {}, self.seq & 0xFFFF)
        self.seq += 1
        data = frame.encode_wire(packet) if not self.flushed else frame.encode_frame(packet)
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
            raise RuntimeError("the board did not answer HELLO")
        ack = got[1]
        if not ack["proto_accepted"]:
            raise RuntimeError(f"HELLO refused: {CODE_NAMES.get(ack['refuse_code'], ack['refuse_code'])}")
        if bytes(ack["schema_hash"]) != SCHEMA_HASH:
            raise RuntimeError("the firmware speaks another protocol schema than this checkout (schema_mismatch)")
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


def repo_commit():
    try:
        out = subprocess.run(["git", "-C", REPO, "rev-parse", "HEAD"], capture_output=True, text=True, timeout=10)
        return out.stdout.strip() or "unknown"
    except OSError:
        return "unknown"


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def write_record(gate, script_path, *, started_at, rig, firmware, parameters, summary, proposed_bar, verdict,
                 raw_tables, notes="", phase="phase1", records_dir=None):
    """Writes record.json and raw/<name>.csv.gz (one per table: a header row, then rows); the folder."""
    root = records_dir or os.path.join(BENCH, "records", phase)
    day = started_at[:10].replace("-", "")
    n = 1
    while os.path.exists(os.path.join(root, f"{gate}-{day}-{n}")):
        n += 1
    record_id = f"{gate}-{day}-{n}"
    folder = os.path.join(root, record_id)
    os.makedirs(os.path.join(folder, "raw"))
    raw_files = []
    for name, (header, rows) in raw_tables.items():
        text = io.StringIO()
        writer = csv.writer(text, lineterminator="\n")
        writer.writerow(header)
        writer.writerows(rows)
        data = gzip.compress(text.getvalue().encode("utf-8"), mtime=0)
        rel = f"raw/{name}.csv.gz"
        with open(os.path.join(folder, rel), "wb") as fh:
            fh.write(data)
        raw_files.append({"path": rel, "sha256": _sha256(data), "bytes": len(data)})
    with open(script_path, "rb") as fh:
        script_sha = _sha256(fh.read())
    doc = {
        "schema": "edubotics-bench-record/1",
        "record_id": record_id,
        "gate": gate,
        "script": "native/bench/" + os.path.basename(script_path),
        "script_sha256": script_sha,
        "repo_commit": repo_commit(),
        "started_at": started_at,
        "operator": "owner",
        "rig": rig,
        "firmware": firmware,
        "parameters": parameters,
        "raw_files": raw_files,
        "summary": summary,
        "proposed_bar": proposed_bar,
        "verdict_by_script": verdict,
        "notes": notes,
    }
    with open(os.path.join(folder, "record.json"), "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=2, sort_keys=True)
        fh.write("\n")
    return folder


def utc_now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def firmware_of(ack, image_sha256=""):
    return {"variant": VARIANT_NAMES.get(ack["variant"], str(ack["variant"])), "build_number": ack["build_number"],
            "sha256": image_sha256}


def rig_from(args, ack=None):
    board = f"hat_a:{ack['mac'].hex(':')}" if ack else "hat_a"
    return {"arm_serial": args.arm_serial, "arm_role": "follower", "board": board, "supply": args.supply,
            "pc": {"model": args.pc_model, "os_build": args.os_build, "cpu": args.cpu, "ram_gb": args.ram_gb,
                   "power": args.power},
            "camera_mounted": "none"}


def add_rig_arguments(parser):
    """The rig fields of the record (appendix proofs §1.1); the operator states them."""
    parser.add_argument("--arm-serial", default="unknown", help="the V1's vendor sticker serial, e.g. V1-0001")
    parser.add_argument("--supply", default="unknown", help="V, A, connector, fuse")
    parser.add_argument("--pc-model", default="unknown")
    parser.add_argument("--os-build", default="unknown")
    parser.add_argument("--cpu", default="unknown")
    parser.add_argument("--ram-gb", type=float, default=0)
    parser.add_argument("--power", choices=("battery", "mains", "unknown"), default="unknown")
    parser.add_argument("--image-sha256", default="",
                        help="sha256 of the flashed app (build/<variant>/BUILD-MANIFEST.json)")
    parser.add_argument("--notes", default="")
    parser.add_argument("--records-dir", default=None, help="default: native/bench/records/phase1")
