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
it fires into it. For the same reason a chip that restarts itself (REBOOT) never comes back here: ``off_and_on`` is what follows."""

from __future__ import annotations

import contextlib
import json
import os
import select
import socket
import sys
import threading
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fwbuild  # noqa: E402
import qemu_board as qb  # noqa: E402
from edubotics_boardproto import frame, unpack  # noqa: E402

WORK = "/tmp/board"


# How long before the word for it a thing the board suffered from can have happened, s.
ANSWER_S, PROBE_S, SILENT_S, WATCHDOG_S = 0.25, 3.0, 0.5, 1.5
SLOT_S = 0.02                              # a torn reading: its cycle and the one before
STOOD_STILL_S = 0.1                        # half of what the board's own monitor waits before it restarts the chip


def why(frames, lates, restart, since):
    """Why what failed from the container's second ``since`` on may be this computer's doing and not the board's; ``""``: it is not.
    Something the board suffered from, AND this computer seen late in that very moment (``lates``: ``(s, for how long)``, of
    ``qemu_board.py``'s witnesses). Asked about a whole attempt that witness had something to say in 43 of 48 good ones, so it said nothing.

    ``restart``: ``(s, its reason)``. A chip that starts again by itself is a fault of the board, unless this computer stood still
    right before it, or it is this emulator's own: in 1 of 200 starts the interrupt watchdog fires while both cores idle."""
    def late(at, before):
        """The longest it was late at once. Added up, the small delays of a busy computer had come to a standstill that never was."""
        return max((held for end, held in lates if end >= at - before and end - held <= at), default=0.0)
    said, states, torn = [], 0, []
    for at, name, fields, _seq in frames:
        if at < since:
            continue
        if name == "ACK" and qb.CODE.get(fields["result"]) in qb.LATE and late(at, ANSWER_S):
            said.append(f"a servo's reply came too late for the {qb.CODE[fields['result']]} at {at:.2f} s")
        elif name == "HELLO_ACK" and (qb.CODE.get(fields["probe_code"]) in qb.LATE or unread(fields)) and late(at, PROBE_S):
            said.append(f"a servo's reply came too late for the probe before {at:.2f} s")
        elif name == "EVENT" and qb.CODE.get(fields["code"]) == "bus_fault_latched" and late(at, SILENT_S):
            said.append(f"its bus was silent at {at:.2f} s")
        elif name == "STATE":
            states += 1
            torn += [at] * bool(fields["missed_mask"] and late(at, SLOT_S))
    if len(torn) * 10 > states:
        said.append(f"{len(torn)} of {states} readings torn while this computer was late")
    if restart is not None and restart[0] >= since and (restart[1] == "int_wdt" or late(restart[0], WATCHDOG_S) >= STOOD_STILL_S):
        said.append(f"it started again by itself at {restart[0]:.2f} s ({restart[1]})")
    return ", ".join(said)


def unread(fields):
    """An unreadable model is a wrong model to the board, as to today's driver: one that was read as 0."""
    return qb.CODE.get(fields["probe_code"]) == "model" and any(servo["present"] and not servo["model"] for servo in fields["servos"])


class Served(qb.QemuBoard):
    def __init__(self, flash, arm):
        self.heard = []                        # (container s, name, fields, seq) of every frame of the app that reached the board
        self._app = self._next = None
        self._arm = arm
        self._listens = threading.Event()      # the chip has booted
        os.makedirs(WORK, exist_ok=True)
        super().__init__(fwbuild.qemu_path(), flash, WORK, qb.fs.v1_arm(gravity=False, **arm))     # why without gravity: ``qemu_board._arm``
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
        board, decoder = self, frame.StreamDecoder()
        while data := self._app.recv(65536):
            while board._next is not None:
                board = board._next
            if not board._listens.is_set():
                continue
            for packet in decoder.feed(data):
                name, fields = unpack(packet)
                board.heard.append((board.now(), name, fields, packet.seq))
            with contextlib.suppress(OSError):     # its power has just gone
                board.raw(data)

    def off_and_on(self):
        """The power goes and comes back: another board over the same flash, on the app's same line, its arm as it lay at first. It has
        a clock and lists of its own: what was said before is forgotten."""
        self._listens.clear()
        self.close()
        after = Served(None, self._arm)
        after._app, self._next = self._app, after
        return after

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
        """What the board said from frame ``since`` on because a servo's reply had come too late, by the names of its codes."""
        answers = [qb.CODE.get(f["result"]) for f in self.named("ACK", since)]
        answers += ["missing" if unread(f) else qb.CODE.get(f["probe_code"]) for f in self.named("HELLO_ACK", since)]
        return [code for code in answers if code in qb.LATE]

    def excuse(self, since=0.0):
        """``why`` for this board, and how busy the computer is."""
        restart = (self.first_restart, self.first_reason) if self.restarted_by_itself() else None
        said = why(self.frames, self.bus.told()[2] + self.waited, restart, since)
        return said and f"{said}; load {os.getloadavg()[0]:.0f} on {len(os.sched_getaffinity(0))} processors"

    QUESTIONS = ("ask_bus", "ask_servo", "count", "excuse", "hook", "late", "now", "off_and_on", "told", "turn", "written")


def main():
    flash, arm, port = sys.argv[1], json.loads(sys.argv[2]), int(sys.argv[3])
    board = Served(flash, arm)
    with socket.create_server(("0.0.0.0", port)) as listener:
        print(json.dumps("ready"), flush=True)
        # Who asked for this board can be gone before it was there (a test that was killed): then its stdin has ended.
        if listener not in select.select([listener, sys.stdin], [], [])[0]:
            return
        board.serve(listener.accept()[0])
    for line in sys.stdin:
        what, *args = json.loads(line)
        assert what in board.QUESTIONS, what
        said = getattr(board, what)(*args)
        if what == "off_and_on":
            board, said = said, None
        print(json.dumps(said, default=bytes.hex), flush=True)


if __name__ == "__main__":
    try:
        main()
    except BaseException:
        traceback.print_exc()
        sys.stderr.flush()
        os._exit(1)
    os._exit(0)                                # its threads wait for bytes, and the container ends with this process
