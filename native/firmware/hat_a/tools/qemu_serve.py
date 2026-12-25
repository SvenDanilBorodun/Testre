# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The emulated board of ``qemu_board.py`` with the app as its host, for ``native/tests/test_whole_chain.py``.

``native/tests/tools/emulated_board.py`` starts it in the pinned IDF container: ``qemu_serve.py <flash image> <the arm, as JSON>
<port>``. UART0 goes over that TCP port, byte for byte, both ways; the servos stay in here beside QEMU, where a reply reaches it
within its 0.6 ms. On stdin comes one question a line (``[what, …]``), on stdout goes one answer; when stdin ends, so does this.

It is a witness and no judge. ``heard`` is what the app sent, written down BEFORE the board has it; ``frames`` is what the board
said, written down before the app has it; the servos' process writes down each register AFTER the servo has it. All three have
the one clock of this container, so an effect never stands before its cause however slow the computer is.

What reaches the chip before its first PING on the servo bus is dropped: a byte on UART0 while it boots crashes every ESP-IDF image
under this emulator. Whether the real chip minds one is HIL item ``probe-while-booting``. There is no RESET key here: the machine's
reset leaves the chip's watchdog timer running in this emulator, and where the boot takes longer than that has left (up to a second)
it fires into it."""

from __future__ import annotations

import json
import os
import socket
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fwbuild  # noqa: E402
import qemu_board as qb  # noqa: E402
from edubotics_boardproto import frame, unpack  # noqa: E402

WORK = "/tmp/board"


class Served(qb.QemuBoard):
    def __init__(self, flash, bus):
        self.heard = []                        # (container s, name, fields, seq) of every frame of the app that reached the board
        self._app = None
        self._listens = threading.Event()      # the chip has booted
        os.makedirs(WORK, exist_ok=True)
        super().__init__(fwbuild.qemu_path(), flash, WORK, bus)
        self._until_it_listens()

    def _until_it_listens(self):
        """Or a chip that does not come up: then nobody finds it, and ``excuse`` says whether this computer is why."""
        end = time.monotonic() + qb.BOOT_S
        while time.monotonic() < end and not self.restarted_by_itself():
            if qb.fs.PING in self.instructions:
                self._listens.set()
                return
            time.sleep(0.005)

    def serve(self, app):
        app.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self._app = app
        threading.Thread(target=self._read_app, daemon=True).start()

    def _pass_on(self, data):
        if self._app is not None:
            try:
                self._app.sendall(data)
            except OSError:
                pass

    def _read_app(self):
        decoder = frame.StreamDecoder()
        while data := self._app.recv(65536):
            if not self._listens.is_set():
                continue
            for packet in decoder.feed(data):
                name, fields = unpack(packet)
                self.heard.append((self.now(), name, fields, packet.seq))
            self.raw(data)

    # ── the questions ──────────────────────────────────────────────────────
    def count(self):
        """How much there is so far: the ``since`` of a later question."""
        return {"frames": len(self.frames), "heard": len(self.heard), "writes": self.bus.how_many()}

    def told(self, which, since, names):
        """``[container s, name, fields, seq]`` of the board's ``frames`` or the app's ``heard``, from ``since`` on."""
        return [entry for entry in getattr(self, which)[since:] if entry[1] in names]

    def written(self, since):
        """``[container s, register, servo, data]`` of every write to a servo from ``since`` on."""
        return self.writes[since:]

    def ask_bus(self, name, *args):
        return getattr(self.bus, name)(*args)

    def ask_servo(self, sid, name, *args):
        return self.bus.of(sid, name, *args)

    def turn(self, sid, tick):
        """A hand turns a joint to that tick."""
        self.bus.of(sid, "__setattr__", "p", float(tick))

    def late(self, since=0):
        """What the board said from frame ``since`` on because a servo's reply had come too late, by the names of its codes. An
        unreadable model is a wrong model to it, as to today's driver: one that was read as 0."""
        answers = [qb.CODE.get(f["result"]) for f in self.named("ACK", since)]
        for f in self.named("HELLO_ACK", since):
            code = qb.CODE.get(f["probe_code"])
            unread = code == "model" and any(servo["present"] and not servo["model"] for servo in f["servos"])
            answers.append("missing" if unread else code)
        return [code for code in answers if code in qb.LATE]

    def excuse(self):
        """Why what failed may be this computer's doing and not the board's; ``""``: it is not. Two things have to come together:
        the board suffered from it (it started again by itself, a servo answered a command too late, it stopped for a silent bus,
        or one cycle in ten had no whole reading), and ``qemu_board.py``'s own witnesses saw this computer late. A reply that is
        missed now and then is none: that happens in most minutes, and a board shrugs it off."""
        late, states = self.late(), self.named("STATE")
        torn = sum(1 for f in states if f["missed_mask"])
        suffered = [*late, *(["its bus was silent"] if "bus_fault_latched" in self.events() else []),
                    *([f"{torn} of {len(states)} readings"] if torn * 10 > len(states) else []),
                    *(["it started again by itself"] if self.restarted_by_itself() else [])]
        worst_s = self.computer_worst()
        if not suffered or not qb.held_up(self, worst_s):
            return ""
        return (f"{', '.join(suffered)}; the servos or QEMU held up for {worst_s * 1000:.1f} ms at the worst, load "
                f"{os.getloadavg()[0]:.0f} on {len(os.sched_getaffinity(0))} processors")

    QUESTIONS = ("ask_bus", "ask_servo", "count", "excuse", "hook", "late", "told", "turn", "written")


def main():
    flash, arm, port = sys.argv[1], json.loads(sys.argv[2]), int(sys.argv[3])
    board = Served(flash, qb.fs.v1_arm(gravity=False, **arm))     # why without gravity: ``qemu_board._arm``
    with socket.create_server(("0.0.0.0", port)) as listener:
        print(json.dumps("ready"), flush=True)
        board.serve(listener.accept()[0])
    for line in sys.stdin:
        what, *args = json.loads(line)
        assert what in board.QUESTIONS, what
        print(json.dumps(getattr(board, what)(*args), default=bytes.hex), flush=True)


if __name__ == "__main__":
    main()
    os._exit(0)                                # its threads wait for bytes, and the container ends with this process
