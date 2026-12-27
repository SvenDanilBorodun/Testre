# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Spec B's arm link with spec B's board on a simulated arm, on this process's threads and the wall clock, at the other end
of a real pipe (spec C, C4-09). The arm link's own core and threads run (``__main__.run``); only the port is a stand-in,
as in spec B's ``armlink_child``. Needs a C compiler, on Windows MinGW-w64's (``hostbuild``)."""

from __future__ import annotations

import multiprocessing
from pathlib import Path
import sys
import threading

sys.path.insert(0, str(Path(__file__).resolve().parent))
import product_path  # noqa: E402

sys.path.append(str(product_path.REPO / "native" / "devboard"))


def state_says_limp(monkeypatch) -> None:
    """STATE tells every client of no servo under power, whatever they do; HEALTH goes on with what each of them says. The board has
    not done so since it reads them itself (B11), and what the app goes by must not hang on that."""
    from edubotics_armlink.client import ArmLinkClient

    makes = ArmLinkClient.from_connection.__func__

    def lies(cls, connection, **given):
        hears = given["on_follower"]
        return makes(cls, connection, **dict(given, on_follower=lambda sample: hears(sample._replace(torque_mask=0))))
    monkeypatch.setattr(ArmLinkClient, "from_connection", classmethod(lies))


class Board:
    """``connection``: the client's end. ``with board.held() as softboard``: the board does nothing meanwhile. ``hangs``: the arm has
    weight (``feetech_sim``)."""

    def __init__(self, pose=(0.0, 0.9, 0.9, 0.0, 0.0, 0.3), *, torque: bool = False, leader: bool = False,
                 leader_late=lambda number: 0.0, hangs: float = 0.0) -> None:
        """``leader_late(n)``: how much later than the servo the PC hands over the answer to the leader's question ``n``, in seconds;
        ``None``: that one is lost."""
        from edubotics_armlink import __main__ as process
        from edubotics_armlink import clock, link
        from edubotics_armlink.transport import Transport
        from edubotics_boardproto import convert
        from edubotics_devboard import armlink_child, feetech_sim, softboard

        ticks = [convert.rad_to_tick(q, sign) for q, sign in zip(pose, convert.JOINT_SIGNS)]
        self.arm = feetech_sim.v1_arm(present=ticks, torque=torque, clock=armlink_child.PacedClock(), hangs=hangs)
        self.softboard = softboard.SoftBoard(self.arm)
        self.port = armlink_child.WallPort(self.softboard)
        self.connection, self._theirs = multiprocessing.Pipe(duplex=True)
        self.link = link.ArmLink(self._theirs, clock=clock.SYSTEM)
        client = self.link.board_client_factory(Transport(self.port))
        result = client.connect()
        assert result.code == "ok", result
        self.link.attach_follower("the soft board", client)
        self.leader = None                   # its simulated servos, where the arm stands
        if leader:
            from edubotics_armlink import leader_bus
            from edubotics_armlink.discovery import LeaderLink

            self.leader = feetech_sim.leader_arm(state="provisioned", present=ticks, clock=feetech_sim.RealClock())
            line = Transport(feetech_sim.LateSerial(self.leader, leader_late, timeout=0.01))
        self.link.attach_leader(LeaderLink("the simulated leader", leader_bus.LeaderBus(line)) if leader else None)
        self.ended = None

        def run() -> None:
            self.ended = process.run(self.link, clock.SYSTEM)
        self._thread = threading.Thread(target=run, daemon=True, name="arm-link")
        self._thread.start()

    def held(self):
        return self.port.lock

    def lose(self, what: str) -> None:
        """The board does the next one of these, and every answer to it gets lost on the way."""
        with self.held():
            self.softboard.answer_late({"trajectory": "TRAJ"}.get(what, what.upper()), None)

    def holds_back(self, what: str, seconds: float) -> None:
        """The board does the next one of these, and every answer to it comes that much later."""
        with self.held():
            self.softboard.answer_late({"trajectory": "TRAJ"}.get(what, what.upper()), seconds * 1e6)

    def restart(self) -> None:
        with self.held():
            self.softboard.reset()

    def press_the_key(self, down: bool = True) -> None:
        with self.held():
            self.softboard.io0_low = down

    def silence(self, servo: int, silent: bool = True) -> None:
        with self.held():
            self.arm.set_silent(servo, silent)

    def goals(self) -> list:
        """What each servo was last told, in radians."""
        from edubotics_boardproto import convert

        with self.held():
            return [convert.tick_to_rad(servo.goal(), 1) for servo in self.arm.servos]

    def writes(self) -> int:
        """How often a goal was written, of all servos together."""
        with self.held():
            return sum(1 for write in self.arm.write_log if write.addr == 41)

    def behind_its_back(self, *servos) -> None:
        """Somebody else switches these servos on, all of them if none is named; each holds where it stands."""
        with self.held():
            for servo in self.arm.servos:
                if not servos or servo.id in servos:
                    servo.reg[42], servo.reg[43] = int(servo.reading()) & 0xFF, int(servo.reading()) >> 8
                    servo.reg[40] = 1

    def stiff(self) -> bool:
        """By the servos' own registers."""
        with self.held():
            return any(servo.reg[40] for servo in self.arm.servos)

    def die(self) -> None:
        """The arm link's process is gone: its end of the pipe closes, nobody sends the board anything."""
        self._theirs.close()

    def close(self) -> None:
        self.link.fail(0)
        self._thread.join(10)
        self._theirs.close()                     # first: on Linux a reader whose own end is closed under it waits for ever
        self.connection.close()
        self.softboard.close()
