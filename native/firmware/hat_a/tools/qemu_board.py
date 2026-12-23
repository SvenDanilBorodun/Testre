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
"""

from __future__ import annotations

import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time

SRC = "/src/native"
for _p in ("protocol", "devboard", os.path.join("firmware", "host")):
    sys.path.insert(0, os.path.join(SRC, _p))

from edubotics_boardproto import _generated as G  # noqa: E402
from edubotics_boardproto import codes, frame, pack, unpack  # noqa: E402
from edubotics_devboard import feetech_sim as fs  # noqa: E402

HOME = (2048, 2465, 2465, 2048, 2048, 2635)
CODE = {c.value: c.name for c in codes.CODES}
CODE[0] = "ok"
STATE = G.ENUMS["kernel_state"]
LATCH = {name: 1 << bit for name, bit in G.BITS["latch"].items()}
KEY_DOWN = 1 << G.BITS["state_flags"]["stop_key_down"]
ATTEMPTS = 5           # of a scenario whose servo replies came late: seen three times in a row at load 65
POWERON = 1
RST = {0: "sw", 4: "panic", 5: "int_wdt", 6: "task_wdt"}  # esp_reset_reason_t as the RTC register's hint
RESET_HINT = 0x3FF480B8  # RTC_CNTL_STORE6_REG, where ESP-IDF's esp_reset_reason_set_hint leaves the reason
BOOT_S = 30.0          # until the board answers PROBE: 1 s on an idle computer, over 6 s seen on an overloaded one


def _connect(path):
    for _ in range(600):
        try:
            s = socket.socket(socket.AF_UNIX)
            s.connect(path)
            return s
        except OSError:
            time.sleep(0.01)
    raise RuntimeError(f"QEMU did not open {path}")


class QemuBoard:
    """One board: QEMU, the simulated bus on its UART1, a host on its UART0, the hooks' line on its UART2."""

    def __init__(self, qemu, flash, work, bus):
        self.bus = bus
        self.frames = []                       # (host s, name, fields, seq)
        self.writes = []                       # (host s, register, {servo id: data}) of every WRITE and SYNC_WRITE
        self.instructions = set()
        self.nonce = 0
        self.beating = False
        self.bad_frames = 0
        self._cmd_id = 0
        self._seq = 0
        self._t0 = time.monotonic()
        self._ctl = b""
        self._rom = b""                        # UART0 as text: the ROM's boot log is on it
        self._send_lock = threading.Lock()
        image = os.path.join(work, "flash.bin")
        shutil.copyfile(flash, image)
        paths = [os.path.join(work, f"uart{k}") for k in range(3)] + [os.path.join(work, "monitor")]
        for path in paths:
            if os.path.exists(path):
                os.unlink(path)
        serials = [arg for path in paths[:3] for arg in ("-serial", f"unix:{path},server=on,wait=on")]
        self._proc = subprocess.Popen(
            [qemu, "-nographic", "-machine", "esp32", "-drive", f"file={image},if=mtd,format=raw", *serials,
             "-monitor", f"unix:{paths[3]},server=on,wait=off"],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self._link, self._bus_line, self._ctl_line = (_connect(path) for path in paths[:3])
        self._monitor = paths[3]
        for target in (self._read_link, self._run_bus, self._read_ctl, self._beat):
            threading.Thread(target=target, daemon=True).start()

    def close(self):
        self._proc.kill()
        self._proc.wait()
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
            self._rom = (self._rom + data)[-4096:]
            for packet in decoder.feed(data):
                name, fields = unpack(packet)
                self.frames.append((self.now(), name, fields, packet.seq))
            self.bad_frames = decoder.bad_frames

    def _run_bus(self):
        pending = b""
        clock = self.bus.clock
        self._bus_line.settimeout(0.02)
        while True:
            # the servos move on while nobody asks: seconds of it caught up at the next packet would be late
            clock.advance_to(max(clock.now_us, int(self.now() * 1e6)))
            self.bus.present(1)  # runs every servo up to now
            try:
                data = self._bus_line.recv(4096)
            except socket.timeout:
                continue
            except OSError:
                return
            if not data:
                return
            pending += data
            while len(pending) >= 4 and len(pending) >= pending[3] + 4:
                size = pending[3] + 4
                raw, pending = pending[:size], pending[size:]
                packet = fs.HostPacket(0, raw, True)
                self.instructions.add(packet.instr)
                for record in fs.write_records(packet):
                    self.writes.append((self.now(), record.addr, record.sid, bytes(record.data)))
                clock.advance_to(max(clock.now_us, int(self.now() * 1e6)))
                self.bus.send(raw)
                replies = self.bus.take_replies()
                if replies:
                    self._bus_line.sendall(replies)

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

    # ── the host ───────────────────────────────────────────────────────────
    def raw(self, data):
        with self._send_lock:
            try:
                self._link.sendall(data)
            except OSError:
                pass

    def send(self, name, **fields):
        if any(f["name"] == "cmd_id" for f in G.MESSAGE_BY_NAME[name]["fields"]) and "cmd_id" not in fields:
            self._cmd_id += 1
            fields["cmd_id"] = self._cmd_id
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

    def hello(self, nonce):
        self.nonce = nonce
        mark = len(self.frames)
        self.send("HELLO", proto=1, host_kind=3, session_nonce=nonce)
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

    def _ask_monitor(self, command, wait=0.05):
        s = _connect(self._monitor)
        s.settimeout(wait)
        out = b""
        try:
            s.sendall(command.encode() + b"\n")
            while True:
                out += s.recv(4096)
        except OSError:
            pass
        finally:
            s.close()
        return out.decode(errors="replace")

    def machine_reset(self):
        """The machine's reset line, as the RESET key's EN pulse."""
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
        told = re.findall(r"0x([0-9a-f]{8})\b", self._ask_monitor(f"xp /1wx {RESET_HINT:#x}"))
        self.machine_reset()
        return RST.get(int(told[-1], 16) & 0x7FFF, told[-1]) if told else "unread"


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
    if not p.expect(board.probe(), "no PROBE_ACK within %.0f s" % BOOT_S):
        return None
    ack = board.hello(nonce)
    if not p.expect(ack is not None, "no HELLO_ACK"):
        return None
    p.equal(STATE_NAME.get(ack["kernel_state"]), state, "kernel state at HELLO")
    p.equal(ack["torque_mask"], mask, "torque mask at HELLO")
    p.equal(CODE.get(ack["probe_code"]), probe, "probe code at HELLO")
    p.expect(ack["boot_id"] != 0, "boot_id is 0")
    p.equal(board.writes[mark:], [], "register writes before a command")
    p.expect(board.instructions <= READS_ONLY, f"the boot sent instructions {sorted(board.instructions)}")
    board.instructions.clear()
    p.equal(ack["features"], board.features, "features (BP_TRACKER, in a bench image that asked for it)")
    return ack


STATE_NAME = {value: name for name, value in STATE.items()}


def cycles(board, p, seconds, what):
    """The 100 Hz cycle over ``seconds``: no slot lost, no frame lost, no reply missed for a latch's time."""
    mark = len(board.frames)
    time.sleep(seconds)
    states = board.named("STATE", mark)
    if not p.expect(len(states) > 50 * seconds, f"{what}: {len(states)} STATEs in {seconds} s"):
        return
    ran = states[-1]["cycle"] - states[0]["cycle"] + 1
    period = (states[-1]["board_us"] - states[0]["board_us"]) / max(1, ran - 1)
    p.equal(len(states), ran, f"{what}: STATEs of {ran} cycles")
    p.expect(9_900 <= period <= 10_300, f"{what}: {period:.0f} µs a cycle by the board's clock")
    p.equal(board.seq_gaps(mark), 0, f"{what}: frames missing on the wire")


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
    p.equal(board.do("ENERGISE"), "ok", "ENERGISE under STOP_KEY")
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
    board.bus.servo(3).poke_u16(16, 0)
    board.bus.set_silent(3, False)
    time.sleep(1.8)
    ack = board.hello(0x73)
    p.equal(CODE.get(ack["probe_code"]) if ack else None, "max_torque", "probe of a servo set up as a leader's")
    board.bus.servo(3).poke_u16(16, 800)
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
    p.equal(sum(h["cycle_overruns"] for h in health), 0, "cycle overruns under the flood")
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
    p.expect(board.writes and {addr for _t, addr, _sid, data in board.writes} == {41} and
             all(len(data) == 1 for _t, _a, _s, data in board.writes), "the run writes one byte at register 41 alone")
    p.equal(board.named("STATE"), [], "STATEs of an image without a kernel")


def ready(board, p, nonce=0x81):
    """The hooked image, the key released, the arm energised: HOLD without a latch."""
    if boot(board, p, state="limp", mask=0, nonce=nonce) is None:
        return False
    board.beating = True
    time.sleep(0.15)  # a motion needs a heartbeat of this session first
    p.equal(board.do("ENERGISE"), "ok", "ENERGISE")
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
    stacks = board.hook("s")
    p.expect(stacks is not None, "no stack reading")
    if stacks:
        free = [int(x) for x in stacks[1:]]
        board.stack_free = {"bus": free[0], "link": free[1]}
        p.expect(min(free) >= 2048, f"stack never used: bus {free[0]} B, link {free[1]} B, at least 2048 expected")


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
    corrupt = sum(f["bus_corrupt"] for f in board.named("HEALTH", mark))
    p.expect(corrupt <= 8, f"{corrupt} corrupt replies: one for each of the handful of flash operations at most")
    ack = board.hello(0x82)
    p.expect(ack is not None and ack["reset_reason"] == POWERON, "the flash write reset the board")
    p.equal([board.bus.torque(sid) for sid in range(1, 7)], [1] * 6, "torque after the flash writes")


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
        writes = len(board.writes)
        crashed = time.monotonic()
        board.hook(command, answer=False)
        reason = board.software_reset(within_s)
        board.restart_s = round(time.monotonic() - crashed, 3)
        if not p.expect(reason in reasons, f"the chip restarted by {reason}, expected {sorted(reasons)}"):
            return
        p.expect(board.restart_s >= after_s, f"restarted after {board.restart_s} s, not before {after_s} s expected")
        board.instructions.clear()
        first = len(board.frames)
        if boot(board, p, state="hold", mask=0x3F, nonce=0x83) is None:
            return
        p.expect(board.event("restart_hold", since=first) and board.event("boot", since=first),
                 f"events after the restart: {board.events(first)}")
        board.beating = True
        time.sleep(0.2)
        held = board.state()
        p.expect(held["latch_mask"] == LATCH["restart_hold"], f"latches after the restart: {held['latch_mask']:#x}")
        p.equal(board.path(tuple(held["goal"]), HOME, 500_000), "latched", "TRAJ before CLEAR_LATCH")
        late = [w for w in board.writes[writes:] if w[0] > board.now() - 0.2]
        p.equal(late, [], "register writes after the restart")

    return scenario


def _arm(**kw):
    # without gravity: its model is today's driver's file, which is not in the container
    return fs.v1_arm(present=HOME, gravity=False, **kw)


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
    "flash": (hooked_flash, _arm),
    # the bus task hangs: the link task's monitor restarts the chip 200 ms after its last progress
    "bus_task_hangs": (crash("h", {"sw"}, 0.15, 5.0), _arm),
    # both hang: only the task watchdog is left, 1 s
    "both_tasks_hang": (crash("H", {"task_wdt"}, 0.8, 10.0), _arm),
    "bus_task_panics": (crash("p", {"panic"}, 0.0, 5.0), _arm),
    "link_task_aborts": (crash("a", {"panic"}, 0.0, 5.0), _arm),
    # the bus task's core takes no interrupt any more: the monitor again, or the interrupt watchdog (300 ms)
    "interrupts_off": (crash("i", {"sw", "int_wdt"}, 0.15, 5.0), _arm),
}


def unanswered(board):
    """The board waited in vain for a servo's reply: the simulated arm answers every packet, but a busy computer
    may bring the answer after the board's 0.6 ms."""
    return (any(h["bus_missed"] for h in board.named("HEALTH")) or
            any(CODE.get(a["probe_code"]) in ("missing", "read_failed") for a in board.named("HELLO_ACK")) or
            any(CODE.get(a["result"]) in ("read", "read_after_energise") for a in board.named("ACK")))


def run(name, scenario, bus, qemu, flash, work, features):
    """(problems, measurements) of one scenario on a board of its own; begun again, up to ``ATTEMPTS`` times
    and saying so, when it failed and a reply had come too late."""
    for attempt in range(ATTEMPTS):
        p = Problems()
        board = QemuBoard(qemu, flash, work, bus())
        board.features = features
        try:
            scenario(board, p)
        except Exception as exc:  # noqa: BLE001 - a scenario that breaks is a failed scenario, with its reason
            p.append(f"{type(exc).__name__}: {exc}")
        finally:
            board.close()
        if not p or not unanswered(board) or attempt == ATTEMPTS - 1:
            break
        print(f"qemu-board {name}: again, the simulated arm answered too late ({p[0]})", flush=True)
    told = {key: getattr(board, key) for key in ("stack_free", "flash_gap_us", "restart_s") if hasattr(board, key)}
    print(f"qemu-board {name}: {'ok' if not p else 'FAILED'} {told or ''}", flush=True)
    for problem in p:
        print(f"    {problem}", flush=True)
    return p, told


def run_all(variant, qemu, shipped, hooked, work, tracker=False):
    """{name: problems} and {name: measurements} of every scenario of the variant."""
    problems, told = {}, {}
    plan = [("shipped", shipped, DIAG_SHIPPED if variant == "diag" else KERNEL_SHIPPED)]
    if hooked:
        plan.append(("hooked", hooked, HOOKED))
    for kind, flash, scenarios in plan:
        for name, (scenario, bus) in scenarios.items():
            label = f"{kind}_{name}"
            problems[label], told[label] = run(label, scenario, bus, qemu, flash, work, int(tracker))
    return problems, told
