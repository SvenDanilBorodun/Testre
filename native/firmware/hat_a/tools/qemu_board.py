# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The whole HAT (A) image under the pinned image's QEMU, against the simulated V1 (spec B, B09).

``fwbuild.py --qemu-board`` runs this in the container after a build; never by hand. QEMU runs both cores,
FreeRTOS, ESP-IDF's drivers and our two tasks from the merged flash image; its UART0 is the host link (this
script is the host) and its UART1 the servo bus, on whose other end ``feetech_sim.SimBus`` plays six servos.
Two images run: the one just built, byte for byte (``shipped_*``), and a copy with
``qemu_board/qemu_hooks.c`` (``hooked_*``), which can press the BOOT key, hang or crash a task, stall both
cores as a flash erase does, and tell how much stack is left.

QEMU keeps real time but no cycle counts, no cache misses and no wire time (bytes arrive in bursts), always
reads GPIO0 low (so the shipped image holds the BOOT key down here), and has no brown-out detector: what it
says about time is an order, never a measurement of the board. A byte that reaches UART0 while the chip boots
crashes every ESP-IDF image under it, and so does the start after a software reset (its interrupt matrix keeps
the level of a line across the re-routing, and that reset resets no peripheral, as the chip's would): the host
here speaks only once the board's first PING is on the bus, and every software reset is followed by a machine
reset, the reason being read from the RTC register in between. Every scenario returns the list of what was
wrong; the first line of each problem names what was expected.

A servo's reply has 0.6 ms on the board, and the servos here are a program on a computer that does other things too.
They run in a process of their own, so that nothing this script does (reading a flood's answers) delays them; a step
that only prepares a scenario is asked for again when a reply came late, as a host would.

A lost slot, like any other fault, fails its scenario; none is tolerated. A failed scenario is begun again, twice at most
(a fault of the board shows in all three), but only when this computer was late and not the board. Three witnesses:

- The servos' process writes down every time it was late: woken late, whether a packet lay there or not, or busy with a
  question of ours.
- It knows whether it answered every packet in full. If it did, a reply the board missed was held up between the two.
- Linux counts how long QEMU's threads stood ready and did not run (/proc/<pid>/task/*/schedstat).

They are not asked when the board lost a slot in whose cycle none of them speaks (``boards_own``), nor when it panicked,
nor when it restarted itself and this computer was never late for half of the time that restart needs (``RESTARTS_S``, the
firmware's own monitor among them): a few milliseconds bring none (they hid a link task that starved the idle task, and a
firmware that restarted itself in half of its starts, 2026-12-24). How often a scenario was begun again is in the manifest, and a failure says how
busy the computer was. Measured 2026-12-24 over 3 632 lost slots, most of them on a computer made busy: the servos late in
that very cycle 3 579 times, QEMU's threads alone 52, neither once. What no witness sees is a virtual machine that is
itself kept waiting: Linux inside it counts nothing then (load 3 there, 73 on the computer around it).

And now and then, on a quiet computer too, one emulated core stands still, and the interrupt watchdog or our own monitor
restarts the chip. Read with a debugger (2026-12-24): a core asleep in WAITI while its tick was pending and enabled, which no
ESP32 can; at another time one in the middle of plain computing. This QEMU did not wake it, or the computer around the
virtual machine did not run the processor it sat on, which no witness in here sees. Afterwards a core whose tick our
firmware had switched off or masked looks the same, and a restart by our monitor leaves nothing to read at all. What tells
them apart is how often. So such a restart (``unexplained``) is begun again, but counted over the whole run, and more than
``UNEXPLAINED``, and one more for every hundred starts, are the board's fault (``Tally``). A panic, the task watchdog, a
reason nobody could read are the board's at once.

Which core it was says the byte ``int_wdt_cpu1_ticked``, never the panic record's EXCCAUSE, which names core 0 always:
v6.1.1's ``highint_hdl.S`` reads the byte as a word, whose other three are never all zero in our image. And do not ask
QEMU for the registers of a machine that runs: ``info registers`` writes the register window back while it prints and
crashes it; stopped for each look, machines stood still for 7 to 10 s now and then (both tried, 2026-12-24).
"""

from __future__ import annotations

import gc
import multiprocessing
import os
import re
import select
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
from typing import NamedTuple, Optional

SRC = "/src/native"
for _p in ("protocol", "devboard", os.path.join("firmware", "host")):
    sys.path.insert(0, os.path.join(SRC, _p))

from edubotics_boardproto import _generated as G  # noqa: E402
from edubotics_boardproto import NAMES_STOPS, codes, frame, pack, unpack  # noqa: E402
from edubotics_boardproto.reference.collision import gravity_tau  # noqa: E402
from edubotics_devboard import feetech_sim as fs  # noqa: E402

HOME = (2048, 2465, 2465, 2048, 2048, 2635)
CODE = {c.value: c.name for c in codes.CODES}
CODE[0] = "ok"
STATE = G.ENUMS["kernel_state"]
LATE = ("read", "read_after_energise", "missing", "read_failed")   # what a servo that answers too late looks like
LATCH = {name: 1 << bit for name, bit in G.BITS["latch"].items()}
KEY_DOWN = 1 << G.BITS["state_flags"]["stop_key_down"]
ARMED = 1 << G.BITS["state_flags"]["detector_armed"]
REPEATS = 2            # of a scenario that failed while this computer held us up
# A flood asks for four seconds in which nobody was late once: 1 of 11 jobs on GitHub's runners found none in three tries (2026-12-24). More tries hide
# nothing: a slot lost while everybody was on time ends the scenario at once, so a board passes no more often than in one run on a quiet computer.
FLOOD_REPEATS = 5
HELD_UP_S = 0.002      # three times a servo's reply window: a program held up so long answers too late
# How long something must stand still before the chip restarts itself: CONFIG_ESP_TASK_WDT_TIMEOUT_S,
# CONFIG_ESP_INT_WDT_TIMEOUT_MS, core/monitor.h BP_MONITOR_HANG_US. A reason that is none of these counts like the longest.
RESTARTS_S = {"task_wdt": 1.0, "int_wdt": 0.3, "sw": 0.2}
# A sound image: 3 in 1 040 starts at load 19 to 28 (2026-12-24). With these two, a build of 640 starts is red by the emulator alone once in 50 to 300; a
# fault of ours in 2 of 100 starts is found in 95 of 100 such builds, one in half of all starts at about the fifth.
UNEXPLAINED, STARTS_PER_UNEXPLAINED = 2, 100
LATE_S = 0.0007        # just above the window: one reply missed, and with it several more (each is asked for again). On a
                       # quiet computer a program is this late about once in 5 s, so by chance in 1 of 200 cycles
SLOT_US = 10_000
POWERON = 1
RST = {0: "sw", 4: "panic", 5: "int_wdt", 6: "task_wdt"}  # esp_reset_reason_t as the RTC register's hint
RESET_HINT = 0x3FF480B8  # RTC_CNTL_STORE6_REG, where ESP-IDF's esp_reset_reason_set_hint leaves the reason
SEND_S = 5             # how long a board may take no bytes before it counts as dead
MONITOR_S = 20.0       # an answer of QEMU's console: 1 ms, and seconds from a machine that has just crashed
REASON_S = 60.0        # the answers that say why the chip restarted, on such a computer
BOOT_S = 30.0          # until the board answers PROBE: 1 s on an idle computer, over 6 s seen on an overloaded one


class Symbols(NamedTuple):
    """Where an image keeps what its panic handler saw, and where an idle core sleeps."""

    frames: int                 # g_exc_frames: for each core the address of its saved registers
    asleep: range               # esp_cpu_wait_for_intr: WAITI and nothing else
    ticked: int                 # int_wdt_cpu1_ticked: one byte, 1 when core 1's tick came and core 0's is missing


def symbols_of(nm_text) -> Symbols:
    """Of ``nm -S`` of an image's ELF."""
    at = {name: (int(start, 16), int(size, 16)) for start, size, name in
          re.findall(r"(?m)^([0-9a-f]+) ([0-9a-f]+) \w (g_exc_frames|esp_cpu_wait_for_intr|int_wdt_cpu1_ticked)$", nm_text)}
    start, size = at["esp_cpu_wait_for_intr"]
    return Symbols(at["g_exc_frames"][0], range(start, start + size), at["int_wdt_cpu1_ticked"][0])


class Emulator(NamedTuple):
    """QEMU, and what is known of the image it runs."""

    path: str
    symbols: Optional[Symbols] = None


def emulator(path, elf) -> Emulator:
    return Emulator(path, symbols_of(subprocess.run(["xtensa-esp32-elf-nm", "-S", elf], capture_output=True, text=True, check=True).stdout))


def _connect(path):
    end = time.monotonic() + BOOT_S
    while time.monotonic() < end:
        try:
            s = socket.socket(socket.AF_UNIX)
            s.connect(path)
            return s
        except OSError:
            time.sleep(0.01)
    raise RuntimeError(f"QEMU did not open {path} within {BOOT_S:.0f} s (load {os.getloadavg()[0]:.0f})")


def wanted(packet):
    """How many bytes of replies a packet to the servos asks for."""
    if packet[4] == fs.PING:
        return 6
    if len(packet) < 8:
        return 0                       # half of one, from a chip that restarted in the middle of it
    if packet[4] == fs.READ:
        return packet[6] + 6
    return (packet[6] + 6) * (len(packet) - 8) if packet[4] == fs.SYNC_READ else 0


class Servos:
    """The simulated servo bus on QEMU's UART1, in its own process. A bus method is called as ``servos.torque(3)`` and a
    servo's as ``servos.of(3, "poke_u16", 16, 800)``."""

    def __init__(self, bus, line, t0):
        fork = multiprocessing.get_context("fork")
        self._ask, asked = fork.Pipe()
        self._lock = threading.Lock()
        self._process = fork.Process(target=self._run, args=(bus, line, t0, asked), daemon=True)
        self._process.start()

    def _call(self, *what):
        with self._lock:
            self._ask.send(what)
            return self._ask.recv()

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        return lambda *args: self._call("bus", name, *args)

    def of(self, sid, name, *args):
        return self._call("servo", sid, name, *args)

    def told(self):
        """([(host s, register, servo id, data)] of every WRITE and SYNC_WRITE, the instructions seen, [(host s, s)] of
        every time this process was late by ``LATE_S`` or more, the longest it was, s, how many packets were not answered in
        full)."""
        return self._call("told")

    def forget_instructions(self):
        self._call("forget")

    def how_many(self):
        """Writes so far; ``told`` hands every one of them over, which makes the next reply late."""
        return self._call("how many")

    def stop(self):
        self._process.kill()
        self._process.join()

    @staticmethod
    def _run(bus, line, t0, asked):
        gc.disable()                           # it would take ten reply windows at a time
        line.setblocking(False)
        clock, lines, pending, writes, instructions, late, worst = bus.clock, [line, asked], b"", [], set(), [], 0.0
        last_byte, turn, unanswered = 0.0, None, 0

        def up_to_now():
            clock.advance_to(max(clock.now_us, int((time.monotonic() - t0) * 1e6)))

        while True:
            # A turn is the 1 ms this process asks to wait at most, and its work. Whatever else it took, it was late:
            # woken late although a packet lay there, or busy with a question of this script while one came.
            now = time.monotonic()
            if turn is not None:
                held = now - turn - 0.001
                worst = max(worst, held)
                if held >= LATE_S:
                    late.append((now - t0, held))
            turn = now
            # the servos move on while nobody asks: what is caught up at the next packet makes its reply late
            up_to_now()
            bus.present(1)
            ready = select.select(lines, [], [], 0.001)[0]
            if not ready:
                continue
            if asked in ready:
                kind, *what = asked.recv()
                if kind == "told":
                    asked.send((writes, instructions, late, worst, unanswered))
                elif kind == "forget":
                    asked.send(instructions.clear())
                elif kind == "how many":
                    asked.send(len(writes))
                elif kind == "servo":
                    asked.send(getattr(bus.servo(what[0]), what[1])(*what[2:]))
                else:
                    asked.send(getattr(bus, what[0])(*what[1:]))
            if line not in ready:
                continue
            before = time.monotonic()
            data = line.recv(4096)
            if not data:
                lines = [asked]                # QEMU is gone; the questions go on
                continue
            if before - last_byte > 0.05:
                pending = b""                  # a chip that restarted in the middle of a packet
            last_byte = before
            pending += data
            while len(pending) >= 4 and len(pending) >= pending[3] + 4:
                size = pending[3] + 4
                raw, pending = pending[:size], pending[size:]
                if size < 6:
                    continue               # half a packet: see wanted()
                packet = fs.HostPacket(0, raw, True)
                instructions.add(packet.instr)
                writes += [(time.monotonic() - t0, r.addr, r.sid, bytes(r.data)) for r in fs.write_records(packet)]
                up_to_now()
                bus.send(raw)
                replies = bus.take_replies()
                unanswered += len(replies) < wanted(raw)
                if replies:
                    line.sendall(replies)


class QemuBoard:
    """One board: QEMU (its path, or an ``Emulator``), the simulated bus on its UART1, a host on its UART0, the hooks' line on its UART2. ``flash``
    None: it runs on the work folder's flash.bin as it lies there. ``log``: every write to the flash goes into that file
    too (QEMU's blklogwrites)."""

    def __init__(self, qemu, flash, work, bus, log=None):
        self.frames = []                       # (host s, name, fields, seq)
        self.nonce = self._session = 0
        self.beating = False
        self.bad_frames = 0
        self._cmd_id = 0
        self._seq = 0
        self._t0 = time.monotonic()
        self._ctl = b""
        self._rom = b""                        # UART0 as text: the ROM's boot log is on it
        self.starts = 0                        # how often the ROM has begun, and
        self.resets_asked = 0                  # how often we made it: the rest the chip did by itself
        self._send_lock = threading.Lock()
        image = os.path.join(work, "flash.bin")
        if flash is not None:
            shutil.copyfile(flash, image)
        drive = f"file={image},if=mtd,format=raw"
        if log is not None:
            open(log, "wb").close()
            # The log's head is written after every write, and nothing is ever flushed: QEMU stops a core until the disk
            # has it, on a busy one for longer than the interrupt watchdog waits (38 of 42 updates failed so, 2026-12-24).
            drive = (f"if=mtd,driver=blklogwrites,file.driver=file,file.filename={image},file.cache.no-flush=on,log.driver=file,"
                     f"log.filename={log},log.cache.no-flush=on,log-super-update-interval=1")
        paths = [os.path.join(work, f"uart{k}") for k in range(3)] + [os.path.join(work, "monitor")]
        for path in paths:
            if os.path.exists(path):
                os.unlink(path)
        serials = [arg for path in paths[:3] for arg in ("-serial", f"unix:{path},server=on,wait=on")]
        self._words_of_qemu = tempfile.TemporaryFile()     # noqa: SIM115 - what QEMU says of itself, closed with the board
        path, self._symbols = qemu if isinstance(qemu, Emulator) else (qemu, None)
        self._proc = subprocess.Popen(
            [path, "-nographic", "-machine", "esp32", "-drive", drive, *serials,
             "-monitor", f"unix:{paths[3]},server=on,wait=off"],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=self._words_of_qemu)
        self._link, self._bus_line, self._ctl_line = (_connect(path) for path in paths[:3])
        self._link.setsockopt(socket.SOL_SOCKET, socket.SO_SNDTIMEO, struct.pack("ll", SEND_S, 0))
        self._monitor = paths[3]
        self.bus = Servos(bus, self._bus_line, self._t0)
        self.waited = []                       # (host s, s) QEMU's threads stood ready and did not run
        self.lost_itself = 0                   # slots lost while nobody saw this computer late
        self.first_reason = None               # why the chip restarted the first time, and
        self.first_restart = None              # when, host s; the same by this computer's clock:
        self.restarted_at = 0.0
        self.where = ""                        # and where the panic handler found the cores then
        for target in (self._read_link, self._read_ctl, self._beat, self._watch_qemu):
            threading.Thread(target=target, daemon=True).start()

    @property
    def writes(self):
        return self.bus.told()[0]

    @property
    def instructions(self):
        return self.bus.told()[1]

    def qemu_ended(self):
        """In words: that QEMU has ended by itself; None while it runs. Asked before ``close``."""
        code = self._proc.poll()
        if code is None:
            return None
        self._words_of_qemu.seek(0)
        said = self._words_of_qemu.read().decode(errors="replace").split("\n")
        return f"QEMU itself has ended ({code}): {' / '.join(line for line in said if line)[-300:]}"

    def close(self):
        self.bus.stop()
        self._proc.kill()
        self._proc.wait()
        self._words_of_qemu.close()
        for s in (self._link, self._bus_line, self._ctl_line):
            s.close()

    def now(self):
        return time.monotonic() - self._t0

    # ── the lines ──────────────────────────────────────────────────────────
    def _read_link(self):
        decoder = frame.StreamDecoder()
        while True:
            try:
                data = self._link.recv(65536)
            except OSError:
                return
            if not data:
                return
            self.starts += (self._rom[-5:] + data).count(b"rst:0x")
            self._rom = (self._rom + data)[-4096:]
            if self.starts > 1 and self.first_reason is None:
                # now: the next start writes over the first, and those that follow end in QEMU's own crash
                self.first_restart, self.restarted_at = self.now(), time.monotonic()
                reason = self.reset_reason()
                self._read_the_cores(reason)
                self.first_reason = reason     # last: it says that all of it is read
            for packet in decoder.feed(data):
                name, fields = unpack(packet)
                self.frames.append((self.now(), name, fields, packet.seq))
            self.bad_frames = decoder.bad_frames
            self._pass_on(data)

    def _pass_on(self, data):
        """To whoever is the host instead of this script (``qemu_serve.py``); once it is written down here."""

    def _read_ctl(self):
        while True:
            try:
                data = self._ctl_line.recv(256)
            except OSError:
                return
            if not data:
                return
            self._ctl += data

    def _beat(self):
        while self._proc.poll() is None:
            time.sleep(0.05)
            if self.beating:
                self.send("HEARTBEAT", session_nonce=self.nonce)

    def _watch_qemu(self):
        """What the servos' process cannot see: QEMU itself was kept waiting for a processor."""
        folder, before = f"/proc/{self._proc.pid}/task", {}
        while self._proc.poll() is None:
            now, held = {}, 0.0
            try:
                for thread in os.listdir(folder):
                    with open(f"{folder}/{thread}/schedstat", encoding="ascii") as fh:
                        now[thread] = int(fh.read().split()[1]) / 1e9
                    held = max(held, now[thread] - before.get(thread, now[thread]))
            except (OSError, IndexError, ValueError):
                pass                           # a thread that has ended; or a kernel that does not count: no witness
            if held >= LATE_S:
                self.waited.append((self.now(), held))
            before = now
            time.sleep(SLOT_US / 1e6)

    def computer_late(self, start, end):
        """How long this computer was seen to be late between two moments of the host's clock, s."""
        return sum(held for at, held in self.bus.told()[2] + self.waited if at >= start and at - held <= end)

    def answered(self):
        """Every packet to the servos was answered in full."""
        return self.bus.told()[4] == 0

    def computer_worst(self):
        """The longest it was late at once in the whole run, s."""
        return max([self.bus.told()[3]] + [held for _at, held in self.waited])

    # ── the host ───────────────────────────────────────────────────────────
    def raw(self, data):
        """False when the board takes no bytes any more (``SEND_S``): one that has crashed reads none."""
        with self._send_lock:
            try:
                self._link.sendall(data)
                return True
            except OSError:
                return False

    def send(self, name, **fields):
        if any(f["name"] == "cmd_id" for f in G.MESSAGE_BY_NAME[name]["fields"]) and "cmd_id" not in fields:
            self._cmd_id += 1
            fields["cmd_id"] = self._cmd_id
        if name in NAMES_STOPS and "stops" not in fields:
            first = self.wait(lambda n, f: n == "STATE", 1.0, self._session)          # what a board says before its session is another start's
            newest = next((f for _t, n, f, _s in reversed(self.frames[self._session:]) if n == "STATE"), None)
            fields["stops"] = 0 if first is None else newest["stops"]
        self._seq = (self._seq + 1) & 0xFFFF
        self.raw(frame.encode_wire(pack(name, fields, self._seq)))
        return fields.get("cmd_id")

    def wait(self, accept, timeout, since=0):
        """The first frame from index ``since`` on that ``accept(name, fields)`` takes, or None."""
        end = time.monotonic() + timeout
        k = since
        while True:
            while k < len(self.frames):
                if accept(self.frames[k][1], self.frames[k][2]):
                    return self.frames[k]
                k += 1
            if time.monotonic() >= end:
                return None
            time.sleep(0.002)

    def probe(self, timeout=BOOT_S):
        """The board has (re)started, as its boot probe's PINGs show, and answers PROBE."""
        end = time.monotonic() + timeout
        while fs.PING not in self.instructions and time.monotonic() < end:
            time.sleep(0.005)
        while time.monotonic() < end:
            mark = len(self.frames)
            self.send("PROBE")
            if self.wait(lambda n, f: n == "PROBE_ACK", 0.25, mark):
                return True
        return False

    def hello(self, nonce, host_kind=3):
        self.nonce = nonce
        self._session = mark = len(self.frames)
        self.send("HELLO", proto=1, host_kind=host_kind, session_nonce=nonce)
        got = self.wait(lambda n, f: n == "HELLO_ACK" and f["session_nonce"] == nonce, 3.0, mark)
        return None if got is None else got[2]

    def do(self, name, timeout=5.0, **fields):
        """A command and its ACK's result by name (None: no ACK)."""
        mark = len(self.frames)
        cmd_id = self.send(name, **fields)
        got = self.wait(lambda n, f: n == "ACK" and f["cmd_id"] == cmd_id, timeout, mark)
        return None if got is None else CODE.get(got[2]["result"], got[2]["result"])

    def path(self, start, end, span_us):
        return self.do("TRAJ", flags=0, purpose=0, start_at_us=0,
                       points=[{"t_us": 0, "tick": list(start)}, {"t_us": span_us, "tick": list(end)}])

    def named(self, name, since=0):
        return [f for _t, n, f, _s in self.frames[since:] if n == name]

    def events(self, since=0):
        return [CODE.get(e["code"], e["code"]) for e in self.named("EVENT", since)]

    def event(self, code, timeout=5.0, since=0):
        """The frame of the first EVENT ``code`` from index ``since`` on, or None."""
        return self.wait(lambda n, f: n == "EVENT" and CODE.get(f["code"]) == code, timeout, since)

    def state(self):
        """The newest STATE that arrives from now on."""
        got = self.wait(lambda n, f: n == "STATE", 1.0, len(self.frames))
        return None if got is None else got[2]

    def seq_gaps(self, since=0):
        seqs = [s for _t, _n, _f, s in self.frames[since:]]
        return sum(((b - a) & 0xFFFF) - 1 for a, b in zip(seqs, seqs[1:]))

    # ── the hooks and the machine ──────────────────────────────────────────
    def hook(self, line, answer=True, timeout=5.0):
        mark = len(self._ctl)
        self._ctl_line.sendall(line.encode() + b"\n")
        end = time.monotonic() + timeout
        while answer and time.monotonic() < end:
            if b"\n" in self._ctl[mark:]:
                return self._ctl[mark:].split(b"\n")[0].decode().split()
            time.sleep(0.005)
        return None

    def _ask_monitor(self, command):
        """QEMU's own console: what it says to the command."""
        s = _connect(self._monitor)
        s.settimeout(MONITOR_S)
        said = b""
        try:
            s.sendall(command.encode() + b"\n")
            while said.count(b"(qemu) ") < 2:                  # its greeting ends in the first prompt
                data = s.recv(65536)
                if not data:
                    break
                said += data
        except OSError:
            pass
        finally:
            s.close()
        return said.partition(b"(qemu) ")[2].decode(errors="replace")

    def machine_reset(self):
        """The machine's reset line, as the RESET key's EN pulse."""
        self.resets_asked += 1
        self._ask_monitor("system_reset")

    def software_reset(self, timeout):
        """The chip restarts itself within ``timeout``: why, by ESP-IDF's own hint (None: it did not). The
        machine is then reset, since QEMU cannot start the image after a software reset."""
        self._rom = b""
        end = time.monotonic() + timeout
        while b"rst:0x" not in self._rom:
            if time.monotonic() > end:
                return None
            time.sleep(0.002)
        reason = self.reset_reason()
        self.resets_asked += 1                 # the one awaited here
        self.machine_reset()
        return reason

    def reset_reason(self):
        told = re.findall(r"0x([0-9a-f]{8})\b", self._ask_monitor(f"xp /1wx {RESET_HINT:#x}"))
        return RST.get(int(told[-1], 16) & 0x7FFF, told[-1]) if told else "unread"

    def _words(self, address, n):
        """``n`` words of the chip's memory; None when the monitor does not say them."""
        told = re.findall(r"0x([0-9a-f]{8})\b", self._ask_monitor(f"xp /{n}wx {address:#x}").partition(f"{address:08x}:")[2])
        return [int(word, 16) for word in told] if len(told) == n else None

    def _read_the_cores(self, reason):
        """Asked at the chip's restart: where the panic handler found the cores, and which one's tick had not come."""
        frames = (self._words(self._symbols.frames, 2) if self._symbols else None) or (0, 0)
        saved = [self._words(frame, 2) if frame else None for frame in frames]
        self.where = " and ".join("unread" if words is None else f"{words[1]:#x}" for words in saved)
        word = self._words(self._symbols.ticked & ~3, 1) if self._symbols and reason == "int_wdt" else None
        if word is not None:
            missing = 0 if word[0] >> 8 * (self._symbols.ticked & 3) & 0xFF else 1
            slept = saved[missing] is not None and saved[missing][1] in self._symbols.asleep
            self.where += f", core {missing}'s tick missing{', and it slept' if slept else ''}"

    def reason_read(self, timeout=REASON_S):
        """Before a run is judged: a restart that was seen is read to its end. A machine that has just crashed answers its
        monitor late, and a restart without a reason must not look like none."""
        end = time.monotonic() + timeout
        while self.restarted_by_itself() and self.first_reason is None and time.monotonic() < end:
            time.sleep(0.02)

    def restarted_by_itself(self):
        """How often the chip began again although nobody asked it to (the first start is QEMU's; before it there is none). 0
        for a board that a scenario crashes on purpose: its start after that crashes once more, before the machine is reset."""
        return 0 if self.resets_asked else max(0, self.starts - 1)


# ── the scenarios ──────────────────────────────────────────────────────────
class Problems(list):
    def expect(self, condition, text):
        if not condition:
            self.append(text)
        return bool(condition)

    def equal(self, got, want, text):
        return self.expect(got == want, f"{text}: {got!r}, expected {want!r}")


READS_ONLY = {fs.PING, fs.READ, fs.SYNC_READ}


def boot(board, p, *, state, mask, probe="ok", nonce=0x71):
    """Boot to a session: before the host's first byte and until its HELLO is answered no register is
    written, whatever the arm is like."""
    mark = len(board.writes)
    if not p.expect(board.probe(), f"no PROBE_ACK within {BOOT_S:.0f} s"):
        if board.restarted_by_itself():
            p.append(f"the chip restarted by itself: {board.reset_reason()}")
        return None
    ack = board.hello(nonce)
    for _ in range(3):
        if ack is None or probe != "ok" or CODE.get(ack["probe_code"]) not in LATE:
            break
        time.sleep(1.2)                        # the board probes again every second
        ack = board.hello(nonce)
    if not p.expect(ack is not None, "no HELLO_ACK"):
        return None
    p.equal(STATE_NAME.get(ack["kernel_state"]), state, "kernel state at HELLO")
    p.equal(ack["torque_mask"], mask, "torque mask at HELLO")
    p.equal(CODE.get(ack["probe_code"]), probe, "probe code at HELLO")
    p.expect(ack["boot_id"] != 0, "boot_id is 0")
    p.equal(board.writes[mark:], [], "register writes before a command")
    p.expect(board.instructions <= READS_ONLY, f"the boot sent instructions {sorted(board.instructions)}")
    board.bus.forget_instructions()
    p.equal(ack["features"], board.features, "features (BP_TRACKER, in a bench image that asked for it)")
    return ack


STATE_NAME = {value: name for name, value in STATE.items()}


def lost_slots(states):
    """[(from, to, how many)], on the host's clock, of the slots the board skipped: where its cycle count falls behind its
    clock and stays behind (a cycle that only begins late catches up). ``states``: [(host s of its arrival, cycle, board
    µs)]. The frame that travelled fastest ties the two clocks together."""
    if len(states) < 3:
        return []
    zero = min(at - us / 1e6 for at, _cycle, us in states)
    phase = sorted((us - states[0][2] + SLOT_US // 2) % SLOT_US for _at, _cycle, us in states)[len(states) // 2]
    behind = [(us - states[0][2] + SLOT_US // 2 - phase + SLOT_US // 2) // SLOT_US - cycle for _at, cycle, us in states]
    out, level = [], behind[0]
    for k in range(1, len(states)):
        new = min(behind[k:k + 3])
        if new > level:
            out.append((zero + states[k - 1][2] / 1e6, zero + states[k][2] / 1e6, new - level))
            level = new
    return out


def boards_own(board, lost):
    """Those of ``lost`` in whose cycle no witness speaks: nobody was late, and in that tenth of a second (HEALTH's) the
    board missed no reply that was sent."""
    slot = SLOT_US / 1e6
    missed = [at for at, name, f, _seq in board.frames if name == "HEALTH" and f["bus_missed"]] if board.answered() else []
    return [(start, end, n) for start, end, n in lost if board.computer_late(start - slot, end + slot) < LATE_S and
            not any(start - slot <= at <= end + 0.1 + 2 * slot for at in missed)]


def slots_lost(board, p, since, what):
    """No slot is lost."""
    states = [(at, f["cycle"], f["board_us"]) for at, name, f, _seq in board.frames[since:] if name == "STATE"]
    if not p.expect(len(states) > 2, f"{what}: {len(states)} STATEs"):
        return
    lost = lost_slots(states)
    own = sum(n for _start, _end, n in boards_own(board, lost))
    board.lost_itself += own
    slots = round((states[-1][2] - states[0][2]) / SLOT_US) + 1
    p.expect(not lost, f"{what}: {sum(n for _start, _end, n in lost)} of {slots} slots lost, {own} of them while this "
                       f"computer was on time")


def cycles(board, p, seconds, what):
    """The 100 Hz cycle over ``seconds``: its period, no slot lost, no frame lost."""
    mark = len(board.frames)
    time.sleep(seconds)
    states = board.named("STATE", mark)
    if not p.expect(len(states) > 50 * seconds, f"{what}: {len(states)} STATEs in {seconds} s"):
        return
    ran = states[-1]["cycle"] - states[0]["cycle"] + 1
    times = [f["board_us"] for f in states]
    period = sorted(b - a for a, b in zip(times, times[1:]))[len(times) // 2]
    p.equal(len(states), ran, f"{what}: STATEs of {ran} cycles")
    p.expect(9_900 <= period <= 10_100, f"{what}: {period} µs a cycle by the board's clock")
    slots_lost(board, p, mark, what)
    p.equal(board.seq_gaps(mark), 0, f"{what}: frames missing on the wire")


def energised(board):
    """ENERGISE's answer, asked for again while it is a servo that answered too late."""
    for _ in range(5):
        result = board.do("ENERGISE")
        if result not in LATE:
            break
        time.sleep(0.1)
    return result


def shipped_limp(board, p):
    """The image as built, a limp arm: the boot, the streams, the BOOT key (QEMU holds GPIO0 low)."""
    if boot(board, p, state="limp", mask=0) is None:
        return
    board.beating = True
    cycles(board, p, 2.0, "idle")
    state = board.state()
    p.equal(board.writes, [], "register writes of an idle board")
    p.expect(state and state["flags"] & KEY_DOWN and state["latch_mask"] == LATCH["stop_key"],
             "the BOOT key's pin is low: STOP_KEY expected")
    p.equal(board.do("CLEAR_LATCH", mask=LATCH["stop_key"]), "stop_key_held", "CLEAR_LATCH with the key held")
    p.equal(energised(board), "ok", "ENERGISE under STOP_KEY")
    p.equal(board.path(HOME, HOME, 500_000), "latched", "TRAJ under STOP_KEY")
    p.equal([board.bus.torque(sid) for sid in range(1, 7)], [1] * 6, "torque after ENERGISE")


def shipped_adopts(board, p):
    """The image as built finds a torqued arm, twice: at power-on and after the RESET key."""
    first = boot(board, p, state="hold", mask=0x3F)
    if first is None:
        return
    p.expect(board.event("restart_hold"), "no restart_hold event")
    board.beating = True
    p.equal(board.do("CLEAR_LATCH", mask=LATCH["restart_hold"]), "ok", "CLEAR_LATCH")
    mark = len(board.frames)
    board.beating = False
    time.sleep(0.1)
    board.machine_reset()
    second = boot(board, p, state="hold", mask=0x3F, nonce=0x72)
    if second is None:
        return
    p.expect(first["boot_id"] != second["boot_id"], "the reset kept the boot_id")
    p.expect(board.event("restart_hold", since=mark) and board.event("boot", since=mark),
             "no boot, restart_hold after the reset")
    p.equal(board.writes, [], "register writes of a board that only adopted")
    p.equal([board.bus.torque(sid) for sid in range(1, 7)], [1] * 6, "the arm still holds")


def shipped_wrong_arms(board, p):
    """A servo that does not answer; then it answers, with the leader's Max_Torque_Limit; then as it should."""
    if boot(board, p, state="provision_fault", mask=0, probe="missing") is None:
        return
    board.beating = True
    p.equal(board.do("ENERGISE"), "provision_fault", "ENERGISE with a servo missing")
    board.bus.of(3, "poke_u16", 16, 0)
    board.bus.set_silent(3, False)
    time.sleep(1.8)
    ack = board.hello(0x73)
    p.equal(CODE.get(ack["probe_code"]) if ack else None, "max_torque", "probe of a servo set up as a leader's")
    board.bus.of(3, "poke_u16", 16, 800)
    time.sleep(1.8)
    ack = board.hello(0x74)
    p.equal(STATE_NAME.get(ack["kernel_state"]) if ack else None, "limp", "the fault healed: re-probed every second")
    p.equal(board.writes, [], "register writes over three wrong arms")


def shipped_flood(board, p):
    """A host that floods the link: garbage, half frames, PROBEs, a second HELLO; the cycle never notices."""
    if boot(board, p, state="limp", mask=0) is None:
        return
    board.beating = True
    boot_id = None
    probe = frame.encode_frame(pack("PROBE", {}, 1))
    noise = bytes((k * 73 + 11) & 0xFF for k in range(4096))
    mark = len(board.frames)
    end = time.monotonic() + 3.0
    sent = 0
    while time.monotonic() < end:
        chunk = (noise, probe * 200, probe[:7] * 300)[sent % 3]
        board.raw(chunk)
        sent += 1
        time.sleep(len(chunk) / 200_000)  # the line's own pace: 2 Mbaud
    ack = board.hello(0x75)
    if not p.expect(ack is not None, "no HELLO_ACK after the flood"):
        return
    boot_id = ack["boot_id"]
    p.expect(ack["uptime_ms"] > 3000 and ack["reset_reason"] == POWERON,
             f"the flood reset the board: {ack['reset_reason']}")
    health = board.named("HEALTH", mark)
    slots_lost(board, p, mark, "under the flood")
    p.expect(sum(h["rx_bad_frames"] for h in health) > 100, "the flood reached the decoder")
    board.beating = True
    cycles(board, p, 1.0, "after the flood")
    p.expect(boot_id != 0 and board.do("CONFIG", key=2, reserved=0, value=1000) == "ok", "a command after the flood")


def shipped_diag(board, p):
    """The diag image: PROBE, HELLO, a DIAG_BUS_TIMING run; no kernel command, no write but register 41."""
    if boot(board, p, state="limp", mask=0) is None:
        return
    p.equal(board.do("ENERGISE"), "not_in_variant", "ENERGISE in diag")
    mark = len(board.frames)
    p.equal(board.do("DIAG_BUS_TIMING", shape=4, reserved=0, cycles=50, period_us=10_000), "ok", "DIAG_BUS_TIMING")
    got = board.wait(lambda n, f: n == "DIAG_RESULT", 5.0, mark)
    p.expect(got is not None and got[2]["n"] == 50 and got[2]["corrupt"] == 0, "DIAG_RESULT of 50 cycles")
    writes = board.writes
    p.expect(writes and all((addr, len(data)) == (41, 1) for _t, addr, _sid, data in writes),
             "the run writes one byte at register 41 alone")
    p.equal(board.named("STATE"), [], "STATEs of an image without a kernel")


def ready(board, p, nonce=0x81):
    """The hooked image, the key released, the arm energised: HOLD without a latch."""
    if boot(board, p, state="limp", mask=0, nonce=nonce) is None:
        return False
    board.beating = True
    time.sleep(0.15)  # a motion needs a heartbeat of this session first
    p.equal(energised(board), "ok", "ENERGISE")
    state = board.state()
    return p.expect(state and state["kernel_state"] == STATE["hold"] and state["latch_mask"] == 0, f"HOLD: {state}")


def hooked_motion(board, p):
    """A path, a setpoint stream, the BOOT key in a path, a link loss in a path, the state ring after it."""
    if not ready(board, p):
        return
    end = (HOME[0] + 300, *HOME[1:])
    p.equal(board.path(HOME, end, 1_000_000), "ok", "TRAJ")
    p.expect(board.event("traj_done", 10.0), "no traj_done")
    p.equal(board.state()["goal"][0], end[0], "the goal at the path's end")
    p.equal(board.do("MODE", mode=2, reserved=0), "ok", "MODE SETPOINT")
    for k in range(60):
        board.send("SETPOINT", seq=k, tick=[end[0] - 4 * k, *HOME[1:]], v_ff=[0] * 6, span_us=0)
        time.sleep(0.02)
    time.sleep(0.05)
    goal, newest = board.state()["goal"][0], end[0] - 4 * 59
    p.expect(abs(goal - newest) <= (16 if board.features else 0), f"goal {goal}, the newest setpoint {newest}: the "
             "tracker brakes a stream that ended a few ticks beside it, without it the goal is the row")
    p.equal(board.do("MODE", mode=0, reserved=0), "ok", "MODE HOLD")
    p.equal(board.events().count("setpoint_refused"), 0, "setpoints refused")
    start = tuple(board.state()["goal"])
    for cause, latch in (("key", "stop_key"), ("silence", "link_lost")):
        target = (start[0] + 600, *HOME[1:])
        mark = len(board.frames)
        p.equal(board.path(start, target, 3_000_000), "ok", f"TRAJ before the {cause}")
        time.sleep(0.4)
        if cause == "key":
            board.hook("k1")
        else:
            board.beating = False
        got = board.event(latch, 10.0, mark)
        done = board.event("stop_done", 10.0, mark)
        if p.expect(got and done, f"{cause}: no {latch} and stop_done"):
            state = board.state()
            p.expect(state["kernel_state"] == STATE["hold"] and state["latch_mask"] & LATCH[latch], f"{cause}: {state}")
            held = state["goal"][0]
            p.expect(start[0] < held < target[0], f"{cause}: stopped at {held}")
            time.sleep(0.5)
            p.equal(board.state()["goal"][0], held, f"{cause}: the goal half a second later")
        if cause == "key":
            p.equal(board.do("CLEAR_LATCH", mask=LATCH[latch]), "stop_key_held", "CLEAR_LATCH with the key down")
            board.hook("k0")
            time.sleep(0.1)
        board.beating = True
        time.sleep(0.1)
        p.equal(board.do("CLEAR_LATCH", mask=LATCH[latch]), "ok", f"CLEAR_LATCH after the {cause}")
        start = tuple(board.state()["goal"])
    mark = len(board.frames)
    p.equal(board.do("DIAG_STATE_RING", timeout=5.0, from_index=0, count=1000), "ok", "DIAG_STATE_RING")
    items = board.named("DIAG_STATE_RING_ITEM", mark)
    times = [item["board_us"] for item in items]
    whole = min(1000, board.state()["cycle"])
    p.expect(len(items) >= whole - 60 and times == sorted(times), f"{len(items)} snapshots of the ring's {whole}")
    p.expect(any(item["latch_mask"] & LATCH["link_lost"] for item in items), "the link loss is in the ring")
    cycles(board, p, 1.0, "after the ring")
    stacks(board, p)


def stacks(board, p):
    """What neither task has ever used of its stack, and the link task's longest pass."""
    told = board.hook("s")
    p.expect(told is not None, "no stack reading")
    if told:
        *free, board.link_pass_us = [int(x) for x in told[1:]]
        board.stack_free = {"bus": free[0], "link": free[1]}
        p.expect(board.link_pass_us < 500_000, f"the link task away for {board.link_pass_us} µs: its watchdog waits 1 s")
        p.expect(min(free) >= 2048, f"stack never used: bus {free[0]} B, link {free[1]} B, at least 2048 expected")


def hooked_collision(board, p):
    """The collision stop (B16) on this CPU, its gravity model against an arm that weighs. The image's model is not fitted, so the
    stop is armed only where CONFIG asks for it, here in SETPOINT: the rows and the arm's own weight never trip it; a contact on
    joint 2 does after the debounce, while joint 1 follows its rows, a little behind them. The arm holds where it was read (its hang
    comes with the fit: the vector family ``hold``), not where the rows wanted it, no row moves it, and after CLEAR_LATCH the rows
    run again."""
    if not ready(board, p):
        return
    trip_bit = LATCH["collision"]

    def rows(seconds, tick=HOME, joint1_ticks_s=0):
        begin = time.monotonic()
        while time.monotonic() < begin + seconds:
            ahead = round(joint1_ticks_s * (time.monotonic() - begin))
            board.send("SETPOINT", seq=0, tick=[tick[0] + ahead, *tick[1:]], v_ff=[0] * 6, span_us=0)
            time.sleep(0.02)

    p.equal(board.do("CONFIG", key=1, reserved=0, value=1), "ok", "CONFIG collision_scope_add setpoint")
    p.equal(board.do("MODE", mode=2, reserved=0), "ok", "MODE SETPOINT")
    rows(1.5)
    rest = board.state()
    p.expect(rest["flags"] & ARMED and rest["latch_mask"] == 0, f"at rest: judging and no latch: {rest}")
    mark = len(board.frames)
    board.bus.set_external_load(2, 400.0)
    rows(0.6, joint1_ticks_s=400)
    got = board.event("collision", 2.0, mark)
    if not p.expect(got is not None, "a contact on joint 2 did not trip"):
        return
    states = board.named("STATE", mark)
    touched = next(f for f in states if abs(f["load"][1] - rest["load"][1]) > 300)
    trip = next(f for f in states if f["latch_mask"] & trip_bit)
    p.expect(14 <= trip["cycle"] - touched["cycle"] + 1 <= 16, f"tripped in its {trip['cycle'] - touched['cycle'] + 1}. cycle, "
             "the debounce is 15")
    p.equal(got[2]["joint_mask"], 0x02, "the joints that tripped")
    p.equal((STATE_NAME[trip["kernel_state"]], trip["latch_mask"], trip["torque_mask"]), ("hold", trip_bit, 0x3F),
            "the trip's STATE")
    before = states[states.index(trip) - 1]
    p.expect(before["goal"][0] - before["pos"][0] > 5, f"joint 1 is behind its rows: {before['goal'][0]}, {before['pos'][0]}")
    p.equal(trip["goal"], trip["pos"], "the goal of the trip: the reading")
    rows(1.0, (HOME[0] + 600, *HOME[1:]))
    held = board.state()
    p.expect(STATE_NAME[held["kernel_state"]] == "hold" and
             all(abs(a - b) <= 20 for a, b in zip(held["goal"], trip["goal"])), f"held after the trip: {held}")
    p.equal(board.do("MODE", mode=2, reserved=0), "collision_latched", "MODE SETPOINT under the latch")
    p.equal([board.bus.torque(sid) for sid in range(1, 7)], [1] * 6, "torque after the trip")
    board.bus.set_external_load(2, 0.0)
    p.equal(board.do("CLEAR_LATCH", mask=trip_bit), "ok", "CLEAR_LATCH")
    p.equal(board.do("MODE", mode=2, reserved=0), "ok", "MODE SETPOINT after CLEAR_LATCH")
    rows(1.0, held["goal"])
    p.equal((board.state()["latch_mask"], board.events(mark).count("collision")), (0, 1), "latches and trips after it")
    stacks(board, p)


def hooked_flash(board, p):
    """Flash from the link task: refused in a motion, then 400 ms with both cores stalled in HOLD, then a real
    sector. The arm holds, the board neither resets nor latches, the cycle goes on."""
    if not ready(board, p):
        return
    start = tuple(board.state()["goal"])
    p.equal(board.path(start, (start[0] + 200, *start[1:]), 1_500_000), "ok", "TRAJ")
    mark = len(board.frames)
    moving = board.state()["board_us"]
    answer = board.hook("f400")
    done = board.event("traj_done", 10.0)
    p.expect(answer is not None and answer[1] == "ok" and int(answer[2]) >= 400_000, f"the stall: {answer}")
    p.expect(done is not None and done[2]["board_us"] - moving > 1_000_000, "the path ran to its end first")
    time.sleep(0.5)
    times = [f["board_us"] for f in board.named("STATE", mark)]
    gap = max(b - a for a, b in zip(times, times[1:]))
    p.expect(390_000 <= gap <= 460_000, f"the longest pause of the cycle: {gap} µs")
    board.flash_gap_us = gap
    answer = board.hook("e")
    p.expect(answer is not None and answer[1] == "ok", f"a sector erased, written and read back: {answer}")
    state = board.state()
    p.expect(state["kernel_state"] == STATE["hold"] and state["latch_mask"] == 0, f"after the flash writes: {state}")
    away = board.hook("s")
    board.link_pass_us = int(away[3]) if away else None
    p.expect(away and 400_000 <= board.link_pass_us < 700_000, f"the link task's longest pass, µs: {board.link_pass_us}")
    corrupt = sum(f["bus_corrupt"] for f in board.named("HEALTH", mark))
    p.expect(corrupt <= 8, f"{corrupt} corrupt replies: one for each of the handful of flash operations at most")
    ack = board.hello(0x82)
    p.expect(ack is not None and ack["reset_reason"] == POWERON, "the flash write reset the board")
    p.equal([board.bus.torque(sid) for sid in range(1, 7)], [1] * 6, "torque after the flash writes")


def hooked_flood_never_sleeps(board, p):
    """2.5 s in which the link task never finds its line empty: more comes than it can take (each pass 3 ms longer). This
    core's idle task, which the task watchdog holds to 1 s, still gets its turn."""
    if boot(board, p, state="limp", mask=0) is None:
        return
    board.hook("d3", answer=False)
    noise = bytes((k * 73 + 11) & 0xFF for k in range(65536))
    mark, end, sent = len(board.frames), time.monotonic() + 2.5, 0
    while time.monotonic() < end and board.raw(noise):
        sent += len(noise)
    board.hook("d0", answer=False)
    ack = board.hello(0x76)
    if not p.expect(ack is not None, "no HELLO_ACK after the flood"):
        return
    p.equal((ack["reset_reason"], board.restarted_by_itself()), (POWERON, 0), "the flood reset the board")
    p.expect(sum(h["rx_bad_frames"] for h in board.named("HEALTH", mark)) > 100, f"{sent} bytes reached the decoder")


def hooked_long_cycles(board, p):
    """A cycle of 15 ms runs over one slot: that slot is skipped, and the next cycle starts on time, not at once. And
    ``slots_lost`` tells whose fault it is: these are the board's."""
    if not ready(board, p):
        return
    rounds = 8
    mark, began = len(board.frames), board.now()
    before = board.state()
    for _ in range(rounds):
        board.hook("c15", answer=False)
        time.sleep(0.1)
    after = board.state()
    ran = after["cycle"] - before["cycle"]
    slots = round((after["board_us"] - before["board_us"]) / 10_000)
    # a busy computer loses more slots, never fewer
    p.expect(slots - ran >= rounds, f"{slots} slots and {ran} cycles: {rounds} slots should have been skipped")
    judged = Problems()
    slots_lost(board, judged, mark, "ordered")
    end = board.frames[-1][0]
    if board.computer_late(began, end) < 0.02 * (end - began):       # else no lost slot can be pinned on anybody
        p.expect(judged and board.lost_itself >= rounds / 2,
                 f"of {rounds} slots the board lost by itself {board.lost_itself} were seen as its own: {judged}")
    board.lost_itself = 0                       # ordered, not a fault


def crash(command, reasons, after_s, within_s):
    """A hung or crashed task in a motion: the chip restarts by itself, adopts the held arm and moves nothing."""

    def scenario(board, p):
        if not ready(board, p):
            return
        start = tuple(board.state()["goal"])
        p.equal(board.path(start, (start[0] + 600, *start[1:]), 3_000_000), "ok", "TRAJ")
        time.sleep(0.5)
        board.beating = False
        time.sleep(0.1)
        crashed = time.monotonic()
        board.hook(command, answer=False)
        reason = board.software_reset(within_s)
        board.restart_s = round(time.monotonic() - crashed, 3)
        end = time.monotonic() + MONITOR_S
        while board.first_reason is None and time.monotonic() < end:     # the reader's thread asks where the cores were
            time.sleep(0.01)
        p.equal(board.first_reason, reason, "the reason by which this harness judges a restart")
        if not p.expect(reason in reasons, f"the chip restarted by {reason}, expected {sorted(reasons)}"):
            return
        p.expect(board.restart_s >= after_s, f"restarted after {board.restart_s} s, not before {after_s} s expected")
        board.bus.forget_instructions()
        first, writes = len(board.frames), len(board.writes)
        if boot(board, p, state="hold", mask=0x3F, nonce=0x83) is None:
            return
        p.expect(board.event("restart_hold", since=first) and board.event("boot", since=first),
                 f"events after the restart: {board.events(first)}")
        board.beating = True
        time.sleep(0.2)
        held = board.state()
        p.expect(held["latch_mask"] == LATCH["restart_hold"], f"latches after the restart: {held['latch_mask']:#x}")
        p.equal(board.path(tuple(held["goal"]), HOME, 500_000), "latched", "TRAJ before CLEAR_LATCH")
        p.equal(board.writes[writes:], [], "register writes after the restart")

    return scenario


def hooked_idle_goes_on(board, p):
    """A held arm without a host, a crash after 12 of the 20 s this image counts (300 on the shipped one): limp 20 s after
    the last heartbeat, the restart included, and never before; later by what the RTC's clock is not believed."""
    if not ready(board, p):
        return
    board.beating = False
    quiet = board.now()
    time.sleep(12.0)
    board.hook("a", answer=False)
    if not p.equal(board.software_reset(5.0), "panic", "the chip restarted by"):
        return
    board.bus.forget_instructions()
    mark, first = len(board.writes), len(board.frames)
    if boot(board, p, state="hold", mask=0x3F, nonce=0x84) is None:
        return
    got = board.event("idle_torque_off", 25.0, first)
    if not p.expect(got is not None, "no idle_torque_off"):
        return
    after = got[0] - quiet
    p.expect(19.9 <= after <= 20.0 / 0.95 + 1.0, f"limp after {after:.2f} s without a host")
    p.equal([board.bus.torque(sid) for sid in range(1, 7)], [0] * 6, "torque after the 20 s")
    p.expect(all(addr == 40 for _t, addr, _sid, _data in board.writes[mark:]), "the start wrote nothing but the torque-off")


def _arm(**kw):
    # without gravity: its model is today's driver's file, which is not in the container
    return fs.v1_arm(present=HOME, gravity=False, **kw)


def _heavy_arm():
    # with its weight, by the board's own reference of the driver's model
    bus = _arm()
    bus.gravity = lambda joints: gravity_tau(joints)[1:4]
    return bus


def _missing_servo():
    bus = _arm()
    bus.set_silent(3, True)
    return bus


KERNEL_SHIPPED = {
    "limp": (shipped_limp, _arm),
    "adopts": (shipped_adopts, lambda: _arm(torque=True)),
    "wrong_arms": (shipped_wrong_arms, _missing_servo),
    "flood": (shipped_flood, _arm),
}
DIAG_SHIPPED = {"diag": (shipped_diag, _arm)}
HOOKED = {
    "motion": (hooked_motion, _arm),
    "collision": (hooked_collision, _heavy_arm),
    "flash": (hooked_flash, _arm),
    "long_cycles": (hooked_long_cycles, _arm),
    "flood_never_sleeps": (hooked_flood_never_sleeps, _arm),
    # the bus task hangs: the link task's monitor restarts the chip 200 ms after its last progress
    "bus_task_hangs": (crash("h", {"sw"}, 0.15, 5.0), _arm),
    # it sleeps for ever and the monitor is deaf: its own place under the task watchdog, 1 s
    "bus_task_sleeps": (crash("b", {"task_wdt"}, 0.8, 10.0), _arm),
    # the link task alone sleeps: nothing else misses it, its own place under the task watchdog; or it spins
    "link_task_sleeps": (crash("l", {"task_wdt"}, 0.8, 10.0), _arm),
    "link_task_spins": (crash("L", {"task_wdt"}, 0.8, 10.0), _arm),
    "idle_goes_on": (hooked_idle_goes_on, _arm),
    # both hang: the idle tasks' places under it bite too
    "both_tasks_hang": (crash("H", {"task_wdt"}, 0.8, 10.0), _arm),
    "bus_task_panics": (crash("p", {"panic"}, 0.0, 5.0), _arm),
    "link_task_aborts": (crash("a", {"panic"}, 0.0, 5.0), _arm),
    # the bus task's core takes no interrupt any more: the monitor again, or the interrupt watchdog (300 ms)
    "interrupts_off": (crash("i", {"sw", "int_wdt"}, 0.15, 5.0), _arm),
}


class Tally:
    """Over a whole run: the starts, and the restarts nobody can explain."""

    def __init__(self):
        self.starts = self.unexplained = 0
        self._last = []                        # when the last of them happened, this computer's clock
        self._lock = threading.Lock()

    def add(self, board, worst_s):
        """A board that is judged, once. True: it restarted, nobody can say why, and that has happened too often by now.
        Boards that run beside each other and restart in the same second are one event: the virtual machine had stood still
        in part (four of four at load 62, 2026-12-24)."""
        with self._lock:
            self.starts += 1
            if not unexplained(board, worst_s):
                return False
            if not any(abs(board.restarted_at - at) < 1.0 for at in self._last):
                self.unexplained += 1
            self._last.append(board.restarted_at)
            return self.unexplained > UNEXPLAINED + self.starts // STARTS_PER_UNEXPLAINED


TALLY = Tally()


def unexplained(board, worst_s):
    """A restart on a computer on time that this emulator is known for: a core missed its tick, or our monitor saw the bus
    task stand still."""
    return (board.restarted_by_itself() > 0 and board.first_reason in ("int_wdt", "sw")
            and worst_s < RESTARTS_S[board.first_reason] / 2)


def own_fault(board, worst_s):
    """The board failed by itself, however late this computer was besides."""
    if board.lost_itself:
        return True
    if not board.restarted_by_itself() or unexplained(board, worst_s):
        return False
    return board.first_reason == "panic" or worst_s < RESTARTS_S.get(board.first_reason, max(RESTARTS_S.values())) / 2


def by_itself(board, worst_s, too_often=False):
    """In words: that the chip restarted although nobody asked it to; None when it did not."""
    ended = board.qemu_ended()
    if not board.restarted_by_itself() and not ended:
        return None
    return (f"{board.first_reason}, the cores at {board.where}, this computer late by {worst_s * 1000:.0f} ms at the worst"
            f"{'; ' + ended if ended else ''}{f'; {TALLY.unexplained} such in {TALLY.starts} starts: too many' if too_often else ''}")


def held_up(board, worst_s):
    """This computer, or its QEMU, and not the board, may have failed the scenario. DFU_BEGIN names in its detail the servos that said nothing."""
    if own_fault(board, worst_s):
        return False
    if unexplained(board, worst_s):
        return True
    missed = (any(h["bus_missed"] for h in board.named("HEALTH")) or
              any(CODE.get(a["probe_code"]) in LATE for a in board.named("HELLO_ACK")) or
              any(CODE.get(a["result"]) in LATE or CODE.get(a["result"]) == "dfu_state" and a["detail"] for a in board.named("ACK")))
    if missed and board.answered():
        return True
    slow = any(h["cycle_overruns"] for h in board.named("HEALTH")) or board.restarted_by_itself() > 0
    return (missed or slow) and worst_s > HELD_UP_S


def run(name, scenario, bus, qemu, flash, work, features):
    """(problems, measurements, how often it was begun again) of one scenario, each time on a board of its own."""
    repeats = FLOOD_REPEATS if "flood" in name else REPEATS
    for again in range(repeats + 1):
        p, notes = Problems(), []
        board = QemuBoard(qemu, flash, work, bus())
        board.features = features
        try:
            scenario(board, p)
        except Exception as exc:  # noqa: BLE001 - a scenario that breaks is a failed scenario, with its reason
            p.append(f"{type(exc).__name__}: {exc}")
        board.reason_read()
        worst_s = board.computer_worst()
        too_often = TALLY.add(board, worst_s)
        excused, restarted = held_up(board, worst_s) and not too_often, by_itself(board, worst_s, too_often)
        if restarted and not p and (too_often or own_fault(board, worst_s)):
            p.append("nothing else went wrong, but")
        board.close()
        if restarted:
            (p if p else notes).append(f"the board restarted by itself: {restarted}")
        busy = (f"load {os.getloadavg()[0]:.0f} on {len(os.sched_getaffinity(0))} processors, the servos or QEMU held up "
                f"for {worst_s * 1000:.1f} ms at the worst")
        if not p:
            break
        if not excused or again == repeats:
            p.append(f"begun {again + 1} times; {busy}")
            break
        print(f"qemu-board {name}: again ({'; '.join(p)}; {busy})", flush=True)
    told = {key: getattr(board, key) for key in ("stack_free", "link_pass_us", "flash_gap_us", "restart_s")
            if hasattr(board, key)}
    print(f"qemu-board {name}: {'ok' if not p else 'FAILED'} {told or ''} ({busy})", flush=True)
    for text in p or notes:
        print(f"    {text}", flush=True)
    return p, told, again


def run_all(variant, qemu, shipped, hooked, work, tracker=False, elves=(None, None)):
    """{name: problems}, {name: measurements} and {name: how often it was begun again, where it was} of every scenario of
    the variant. ``elves``: of both images."""
    problems, told, again = {}, {}, {}
    plan = [("shipped", shipped, DIAG_SHIPPED if variant == "diag" else KERNEL_SHIPPED, elves[0])]
    if hooked:
        plan.append(("hooked", hooked, HOOKED, elves[1]))
    for kind, flash, scenarios, elf in plan:
        chip = emulator(qemu, elf) if elf else qemu
        for name, (scenario, bus) in scenarios.items():
            label = f"{kind}_{name}"
            problems[label], told[label], repeats = run(label, scenario, bus, chip, flash, work, int(tracker))
            if repeats:
                again[label] = repeats
    return problems, told, again
