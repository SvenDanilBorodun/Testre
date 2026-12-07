# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Drive the firmware core on the host through ``core_harness`` (spec B, B03). Stdlib only.

``core_harness.c`` links the board core with a recording HAL and a small fake servo bus. A run is
a scenario, one command per line (see the C file); the harness prints every packet the core put
on the servo bus (``bus_tx``) and every byte it wrote to the host link (``link_tx``), each with
the board time. ``run`` decodes them: the link bytes through the protocol's own Python codec,
the bus packets into (id, instruction, parameters).

``serve`` starts the harness as a live board on a pipe pair (``FakeBoardSerial``): the bench
scripts' board client talks to the real core through it in the tests.
"""

from __future__ import annotations

import os
import queue
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
PROTOCOL = os.path.abspath(os.path.join(HERE, "..", "..", "protocol"))
for _path in (HERE, PROTOCOL):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import hostbuild  # noqa: E402
from edubotics_boardproto import frame, pack, unpack  # noqa: E402

INSTR_NAMES = {0x01: "PING", 0x02: "READ", 0x03: "WRITE", 0x82: "SYNC_READ", 0x83: "SYNC_WRITE"}


def rx(name, fields=None, seq=0):
    """A scenario line delivering one frame (and the flush byte) to the board's link."""
    return "rx " + frame.encode_wire(pack(name, fields or {}, seq)).hex()


def rx_bytes(data: bytes):
    return "rx " + bytes(data).hex()


class BusPacket:
    """One instruction packet the core sent: FF FF id len instr params checksum."""

    def __init__(self, t_us: int, raw: bytes):
        self.t_us = t_us
        self.raw = raw
        if len(raw) < 6 or raw[0] != 0xFF or raw[1] != 0xFF or raw[3] != len(raw) - 4:
            raise ValueError(f"not an instruction packet: {raw.hex()}")
        if (~sum(raw[2:-1])) & 0xFF != raw[-1]:
            raise ValueError(f"bad checksum: {raw.hex()}")
        self.id = raw[2]
        self.instr = raw[4]
        self.params = raw[5:-1]

    @property
    def name(self):
        return INSTR_NAMES.get(self.instr, f"0x{self.instr:02x}")

    def written_registers(self):
        """{servo id: (first register, data)} of a WRITE or SYNC_WRITE; {} for anything else."""
        if self.instr == 0x03:
            return {self.id: (self.params[0], bytes(self.params[1:]))}
        if self.instr == 0x83:
            addr, dlen = self.params[0], self.params[1]
            out = {}
            body = self.params[2:]
            for k in range(0, len(body), dlen + 1):
                out[body[k]] = (addr, bytes(body[k + 1:k + 1 + dlen]))
            return out
        return {}

    def __repr__(self):
        return f"<{self.name} id={self.id} params={self.params.hex()}>"


class Result:
    def __init__(self, stdout: str, stderr: str, returncode: int):
        self.stdout = stdout
        self.stderr = stderr
        self.returncode = returncode
        self.bus = []
        self.link = []
        self.notes = []
        for line in stdout.splitlines():
            parts = line.split()
            if not parts:
                continue
            if parts[0] == "bus_tx":
                self.bus.append(BusPacket(int(parts[1]), bytes.fromhex(parts[2])))
            elif parts[0] == "link_tx":
                self.link.append((int(parts[1]), bytes.fromhex(parts[2])))
            else:
                self.notes.append(line)
        decoder = frame.StreamDecoder()
        self.frames = []
        for t_us, chunk in self.link:
            for packet in decoder.feed(chunk):
                name, fields = unpack(packet)
                self.frames.append((name, fields, t_us, packet.seq))
        self.bad_link_frames = decoder.bad_frames

    def named(self, name):
        return [fields for n, fields, _, _ in self.frames if n == name]

    def names(self):
        return [n for n, _, _, _ in self.frames]


def need_cc(test):
    """A missing C compiler fails under GitHub Actions and skips (with its reason) elsewhere."""
    if hostbuild.compiler() is not None:
        return
    reason = "no C compiler (cc) on PATH: the firmware core is not checked here"
    if os.environ.get("GITHUB_ACTIONS"):
        test.fail(reason)
    test.skipTest(reason)


def run(test, variant: int, lines):
    """Build the harness for a variant (1 prod, 2 bench, 3 diag) and run one scenario."""
    need_cc(test)
    binary = hostbuild.build_core(variant)
    env = dict(os.environ)
    env.update(hostbuild.RUN_ENV)
    proc = subprocess.run([binary], input="\n".join(lines) + "\n", capture_output=True, text=True,
                          timeout=600, env=env)
    test.assertNotIn("runtime error", proc.stderr)
    test.assertNotIn("AddressSanitizer", proc.stderr)
    test.assertEqual(proc.returncode, 0, proc.stderr[-4000:])
    return Result(proc.stdout, proc.stderr, proc.returncode)


class FakeBoardSerial:
    """A pyserial-like object whose other end is the core harness in ``--serve`` mode.

    The harness runs the core on simulated time (one bus tick per 10 ms of board time, as fast as
    the host can); ``read`` returns the bytes the board wrote. ``open`` models what a port open does
    to an ESP32 through the HAT's auto-program circuit: ``on_open(dtr, rts)`` returns ``None`` (no
    effect), ``"reset"`` (the board restarts: a new ``boot_id``) or ``"download"`` (the ROM download
    mode: the board answers nothing until an EN pulse — RTS rising while DTR is low — restarts it)."""

    def __init__(self, variant: int, scenario=(), on_open=None):
        binary = hostbuild.build_core(variant)
        env = dict(os.environ)
        env.update(hostbuild.RUN_ENV)
        self._proc = subprocess.Popen([binary, "--serve"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                      stderr=subprocess.PIPE, env=env)
        self._queue: "queue.Queue[bytes]" = queue.Queue()
        self._buf = bytearray()
        self._reader = threading.Thread(target=self._pump, daemon=True)
        self._reader.start()
        self.on_open = on_open or (lambda dtr, rts: None)
        self._dtr = True
        self._rts = True
        self.download_mode = False
        self.is_open = False
        self.timeout = 0.2
        self.open_count = 0
        self.resets = 0
        for line in scenario:
            self._command(line)
        self._command("boot")

    @property
    def dtr(self):
        return self._dtr

    @dtr.setter
    def dtr(self, value):
        self._dtr = bool(value)

    @property
    def rts(self):
        return self._rts

    @rts.setter
    def rts(self, value):
        rising = bool(value) and not self._rts
        self._rts = bool(value)
        if rising and not self._dtr and self.is_open:
            self._reset()  # RTS alone pulls EN low: the ESP32 restarts and boots normally

    def _reset(self):
        self.download_mode = False
        self.resets += 1
        self._command("boot 1")

    def _pump(self):
        stdout = self._proc.stdout
        while True:
            line = stdout.readline()
            if not line:
                return
            parts = line.decode().split()
            if len(parts) == 3 and parts[0] == "link_tx" and not self.download_mode:
                self._queue.put(bytes.fromhex(parts[2]))

    def _command(self, line: str):
        self._proc.stdin.write((line + "\n").encode())
        self._proc.stdin.flush()

    # the pyserial surface the bench client uses
    def open(self):
        self.open_count += 1
        effect = self.on_open(self._dtr, self._rts)
        if effect == "reset":
            self._reset()
        elif effect == "download":
            self.download_mode = True
        self.is_open = True

    def close(self):
        self.is_open = False

    def reset_input_buffer(self):
        self._buf.clear()
        while True:
            try:
                self._queue.get_nowait()
            except queue.Empty:
                return

    def write(self, data: bytes):
        if not self.download_mode:  # the ROM download mode does not run the firmware
            self._command("rx " + bytes(data).hex())
        return len(data)

    def flush(self):
        pass

    def read(self, size: int = 1) -> bytes:
        deadline = time.monotonic() + (self.timeout or 0)
        while len(self._buf) < size:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            try:
                self._buf += self._queue.get(timeout=remaining)
            except queue.Empty:
                break
        out = bytes(self._buf[:size])
        del self._buf[:size]
        return out

    @property
    def in_waiting(self):
        while True:
            try:
                self._buf += self._queue.get_nowait()
            except queue.Empty:
                return len(self._buf)

    def shutdown(self):
        try:
            self._proc.stdin.close()
        except OSError:
            pass
        try:
            self._proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self._proc.kill()
        stderr = self._proc.stderr.read().decode(errors="replace")
        self._proc.stderr.close()
        self._proc.stdout.close()
        return self._proc.returncode, stderr
