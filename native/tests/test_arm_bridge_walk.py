# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Whatever stops the arm after a press wins, at every moment (spec C, C4-09; the check's finding M1).

A press waits: for a reading, for the torque, for the pull-in, for the driver's judgement, for the latches, for the glide's
answer. In each of these the student may press the BOOT key, let go of the arm, or the board may restart. This walks through
random moments on spec B's own board core, arm link and client, over a link that is sometimes slow, and asks the BOARD what
reached it, in its own order. ``EDUBOTICS_WALK_ROUNDS`` makes it longer (a night's run).

One thing no look on this side can close: a stop and a clear that cross on the link. ``CLEAR_LATCH`` names a latch and not
which stop it was seen from, so a second stop of the SAME kind that nobody had heard of yet goes with the first; the board
refuses it only while the key is still down. Then the arm must stand still all the same and the card must say so, which is
held here too, and the walk counts how often it was so."""

from __future__ import annotations

import collections
import os
from pathlib import Path
import random
import sys
import threading
import time

import pytest

TOOLS = Path(__file__).resolve().parent / "tools"
sys.path.insert(0, str(TOOLS))
import product_path  # noqa: E402,F401  (the app's roots)
from edubotics_boardproto import _generated as wire  # noqa: E402
from edubotics_boardproto import codes, texts_de  # noqa: E402

pytestmark = pytest.mark.stack
ROUNDS = int(os.environ.get("EDUBOTICS_WALK_ROUNDS", "15"))
POSE = (0.0, 1.0, 1.0, 0.0, 0.0, 0.3)
CLAW_OUT = 2048 - 24                     # ticks: squeezed shut a little outside its window, so the torque-on pulls it in
WAITS = ("the reading", "the torque", "the new reading", "the pull-in", "the judgement", "the latches", "the glide")
STOP_KEY = 1 << wire.BITS["latch"]["stop_key"]
RESTART_HOLD = 1 << wire.BITS["latch"]["restart_hold"]


class Walk:
    """One board and one bridge for many rounds. ``waits``: ``(name, from, to)`` of the press that runs, on this PC's clock."""

    def __init__(self, seed: int) -> None:
        from board_rig import Board
        from bridge_rig import Rig
        from edubotics_robot.arm_bridge import driver, home
        from edubotics_robot.arm_bridge.link_adapter import LinkAdapter

        self.random = random.Random(seed)
        self.patch = pytest.MonkeyPatch()
        self.patch.setenv("EDUBOTICS_SCENE_CAMERA_PROFILE", "tower_v1")
        self.patch.setattr(driver.node.build_boot_home, "__defaults__", (0.4, 50.0))       # a short way home: many rounds
        self.patch.setattr(home, "CHECKED_AFTER_S", 0.6)
        self.board = Board(POSE)
        self.adapter = LinkAdapter.from_connection(self.board.connection)
        self.adapter.close = self.board.close
        self.waits: list = []
        self.slow: dict = {}
        self.pull_in = 0.0                       # how long the last whole one took; the other waits are milliseconds
        for name, wait in (("energise", "the torque"), ("clear_latch", "the latches"), ("trajectory", "the glide")):
            setattr(self.adapter, name, self._timed(getattr(self.adapter, name), lambda *_, wait=wait: wait))
        self.rig = Rig(self.adapter)
        self.rig.__enter__()
        bridge = self.rig.bridge
        bridge.home._refusal = self._timed(bridge.home._refusal, lambda *_: "the judgement")
        bridge.readings.after = self._timed(bridge.readings.after, lambda *_: (
            "the new reading" if any(name == "the torque" for name, *_ in self.waits) else "the reading"))
        pull_in = driver.node.FeetechArmNode._reading_after_pull_in
        self.patch.setattr(driver.node.FeetechArmNode, "_reading_after_pull_in", self._timed(pull_in, lambda *_: "the pull-in"))
        self.heard: list = []
        self.crossed = 0
        on_event = bridge.events.on_event

        def hears(event) -> None:
            self.heard.append((time.monotonic(), event.code))
            on_event(event)
        bridge.events.on_event = hears
        set_out = bridge.home.set_out
        self.set_out = (0, 0)

        def sets_out() -> int:
            self.waits.clear()
            self.heard.clear()
            self.set_out = self.mark()
            return set_out()
        bridge.home.set_out = sets_out
        self.let_go_at, lets_go = float("inf"), bridge.power.let_go

        def lets_it_go():
            self.let_go_at = time.monotonic()
            return lets_go()
        bridge.power.let_go = lets_it_go

    def _timed(self, function, name):
        """``self.slow``: how long the way there and the way back of each wait take, on a slow PC or a sick link."""
        def timed(*given):
            called = name(*given)
            begun = time.monotonic()
            there, back = self.slow.get(called, (0.0, 0.0))
            time.sleep(there)
            try:
                return function(*given)
            finally:
                time.sleep(back)
                self.waits.append((called, begun, time.monotonic()))
                if called == "the latches":      # so the pull-in before it was a whole one
                    self.pull_in = next((ended - begun for name, begun, ended in self.waits if name == "the pull-in"), 0.0)
        return timed

    def close(self) -> None:
        try:
            self.rig.__exit__(None, None, None)
        finally:
            self.patch.undo()

    # ── the board's own memory ─────────────────────────────────────────────
    def mark(self) -> tuple:
        """Where the board's two lists end now. Its clock goes in steps of a cycle, so only its order tells what came after."""
        with self.board.held():
            return len(self.board.softboard.host_frames), len(self.board.softboard.received())

    def commands(self, since: int) -> list:
        """``(this PC's time, name, fields, result)`` of every command that reached the board since then, a repeated one once."""
        board = self.board
        with board.held():
            began = board.arm.clock._t0 / 1e9
            results = {fields["cmd_id"]: fields["result"] for _, name, fields, _ in board.softboard.received() if name == "ACK"}
            seen, found = set(), []
            for _, name, fields, at in board.softboard.host_frames[since:]:
                number = fields.get("cmd_id")
                if number is not None and number not in seen:
                    seen.add(number)
                    found.append((began + at / 1e6, name, fields, results.get(number)))
        return found

    def told(self, code: str, since: int):
        """When the board said this since then, on this PC's clock."""
        board = self.board
        with board.held():
            began = board.arm.clock._t0 / 1e9
            return next((began + at / 1e6 for _, name, fields, at in board.softboard.received()[since:]
                         if name == "EVENT" and fields["code"] == codes.BY_NAME[code].value), None)

    def kernel(self) -> dict:
        with self.board.held():
            return self.board.softboard.view()

    # ── one round ──────────────────────────────────────────────────────────
    def limp(self) -> None:
        from std_srvs.srv import SetBool

        assert self.rig.call(SetBool, "/v1/set_torque", data=False).success
        self.rig.until(lambda: self.kernel()["torque_mask"] == 0)
        with self.board.held():
            for servo, angle in zip(self.board.arm.servos, POSE):
                servo.p += 2048 + round(angle / 0.0015339807878856412) - servo.reading()
            claw = self.board.arm.servos[5]
            claw.p += CLAW_OUT - claw.reading()

    def tap(self) -> None:
        """A short one. On a loaded PC the simulated board falls behind, and one of 60 ms can pass between its cycles."""
        self.board.press_the_key()
        self.rig.until(lambda: self.kernel()["key_down"])
        time.sleep(0.03)
        self.board.press_the_key(False)

    def round(self) -> tuple:
        """``(what came, in which wait, what is wrong)``."""
        from std_srvs.srv import SetBool

        self.limp()
        if self.random.random() < 0.7:           # something stands already: this press would clear it
            self.tap()
            self.rig.until(lambda: "stop_key" in self.rig.bridge.readings.newest.latches)
            self.rig.until(lambda: not self.kernel()["key_down"])
        what = self.random.choice(["the key", "the key", "the student lets go", "the board restarts"])
        self.slow = {wait: (self.random.uniform(0, 0.02), self.random.uniform(0, 0.2)) for wait in WAITS if wait != "the pull-in"}
        lasts = self.pull_in + sum(sum(ways) for ways in self.slow.values())
        moment = self.random.uniform(-0.03, lasts)
        came = {}

        def comes() -> None:
            came["commands"], came["said"] = self.mark()
            if what == "the key":
                self.tap()
            elif what == "the board restarts":
                self.board.restart()
                with self.board.held():
                    came["at"] = (self.board.arm.clock._t0 + self.board.arm.clock.now_us * 1000) / 1e9
            else:
                self.rig.call(SetBool, "/v1/set_torque", data=False)
        later = threading.Timer(max(moment, 0.0), comes)
        later.start()
        time.sleep(max(-moment, 0.0))
        self.rig.activate()
        later.join()
        time.sleep(0.35 + lasts)
        stopped = {"the key": lambda: self.told("stop_key", came["said"]),
                   "the board restarts": lambda: came["at"],
                   "the student lets go": lambda: next((at for at, name, *_ in self.commands(came["commands"])
                                                        if name == "TORQUE_OFF"), None)}[what]()
        assert stopped is not None, f"{what} did not reach the board"
        at_the_press = {"the key": lambda: self.told("stop_key", self.set_out[1]),
                        "the board restarts": lambda: self.told("boot", self.set_out[1]),
                        "the student lets go": lambda: next((at for at, name, *_ in self.commands(self.set_out[0])
                                                             if name == "TORQUE_OFF"), None)}[what]()
        before = at_the_press is None            # the press set out when this was over: it may clear it
        within = [name for name, begun, ended in self.waits if begun <= stopped <= ended]
        wrong = [] if before else self._wrong(what, stopped, came)
        self._rested()
        return what, "before" if before else within[0] if within else "between" if stopped < self.waits[-1][2] else "after", wrong

    def _wrong(self, what: str, stopped: float, came: dict) -> list:
        """What reached the board after the stop, and did something there."""
        latch, code = {"the key": (STOP_KEY, "stop_key"), "the board restarts": (RESTART_HOLD, "restart_hold"),
                       "the student lets go": (0, "")}[what]
        if latch and self.told(code, came["said"]) is None:
            latch = 0                            # a board that restarted under a limp arm holds nothing
        wrong, crossed = [], False
        for at, name, fields, result in self.commands(came["commands"]):
            if at <= stopped or result != 0:
                continue
            if name == "TRAJ":
                wrong.append("the arm drives home after the stop")
            if name == "CLEAR_LATCH" and fields["mask"] & latch:
                sent = next(begun for wait, begun, _ in self.waits if wait == "the latches")
                if any(heard < sent and heard_of == code for heard, heard_of in self.heard):
                    wrong.append("the latch of a later stop was cleared")
                else:
                    crossed = True
            if name == "ENERGISE" and what == "the student lets go":     # else the two crossed, and the „off“ is said once more
                if next(begun for wait, begun, _ in self.waits if wait == "the torque") > self.let_go_at:
                    wrong.append("the arm is stiffened after the student let go")
        if what == "the student lets go" and self.kernel()["torque_mask"]:
            wrong.append("the arm is stiff, and the student's „off“ was the last word")
        self.crossed += crossed
        if not crossed and self.kernel()["latch"] & latch != latch:
            wrong.append("the board holds no latch any more")
        state = self.rig.states[-1]["state"]
        if state == "activating" or state == "active" and latch:
            wrong.append(f"the card says {state}")
        if wrong:                                # everything of this round, in seconds from the stop
            wrong += [f"{begun - stopped:+.3f} … {ended - stopped:+.3f} {name}" for name, begun, ended in self.waits]
            wrong += [f"{at - stopped:+.3f} {name} {fields.get('mask', '')} -> {result}"
                      for at, name, fields, result in self.commands(came["commands"])]
            wrong += [f"{heard - stopped:+.3f} the bridge heard {code}" for heard, code in self.heard]
        return wrong

    def _rested(self) -> None:
        """The next press works, whatever this round was. Not always the very next: on a loaded PC the arm link shakes hands with the
        simulated board now and then, and a press in that moment is refused, with the word to try again."""
        self.slow = {}
        self.rig.until(lambda: self.rig.states[-1]["state"] != "activating")
        end = time.monotonic() + 15.0
        while time.monotonic() < end:
            if self.rig.activate().success:
                self.rig.until(lambda: self.rig.states[-1]["state"] != "activating")
                if self.rig.states[-1]["state"] == "active":
                    return
            time.sleep(0.2)
        raise AssertionError(f"nothing activates the robot any more: {self.rig.states[-1]}, {self.kernel()}")


@pytest.mark.parametrize("seed", [11, 12, 13])
def test_what_stops_the_arm_after_a_press_wins_at_every_moment(seed, record_property):
    walk = Walk(seed)
    fell: collections.Counter = collections.Counter()
    try:
        walk.tap()                               # one press that nothing stops, for the length of a pull-in
        walk.limp()
        walk._rested()
        for number in range(ROUNDS):
            what, within, wrong = walk.round()
            fell[within] += 1
            assert wrong == [], f"round {number}, {what}, in {within}:\n" + "\n".join(wrong)
    finally:
        walk.close()
    record_property("moments", dict(sorted(fell.items())))
    print(dict(sorted(fell.items())), f"a pull-in: {walk.pull_in:.2f} s; crossed on the link: {walk.crossed}")


def test_the_sentence_of_the_stop_stands_on_the_card():
    walk = Walk(5)
    try:
        walk.limp()
        threading.Timer(0.1, walk.tap).start()
        walk.rig.activate()
        walk.rig.until(lambda: walk.rig.states[-1]["message"] == texts_de.sentence("stop_key"))
        time.sleep(1.0)
        assert walk.rig.states[-1]["message"] == texts_de.sentence("stop_key") and walk.kernel()["latch"] & STOP_KEY
    finally:
        walk.close()


# ── an „off“ and a torque-on that meet ────────────────────────────────────────────────────────────────────────

class Meets:
    """A limp arm and a press. ``orders()``: what reached the board since the press, as ``(name, its result, ms from the „off“)``."""

    def __init__(self, monkeypatch) -> None:
        from board_rig import Board
        from bridge_rig import Rig
        from edubotics_robot.arm_bridge.link_adapter import LinkAdapter

        monkeypatch.setenv("EDUBOTICS_SCENE_CAMERA_PROFILE", "legacy")
        self.board = Board(POSE)
        self.adapter = LinkAdapter.from_connection(self.board.connection)
        self.adapter.close = self.board.close
        self.rig = Rig(self.adapter)

    def __enter__(self) -> "Meets":
        self.rig.__enter__()
        try:
            self.rig.until(lambda: not self.is_limp())           # by itself, as after every start
            self.lets_go()
            self.rig.until(self.is_limp)
        except BaseException:
            self.rig.__exit__(None, None, None)
            raise
        time.sleep(0.1)
        with self.board.held():
            self._since = len(self.board.softboard.host_frames)
        return self

    def __exit__(self, *exc) -> None:
        self.rig.__exit__(*exc)

    def lets_go(self) -> None:
        from std_srvs.srv import SetBool

        self.off = time.monotonic()
        assert self.rig.call(SetBool, "/v1/set_torque", data=False, within_s=10.0).success

    def orders(self) -> list:
        with self.board.held():
            began = self.board.arm.clock._t0 / 1e9
            results = {fields["cmd_id"]: fields["result"] for _, name, fields, _ in self.board.softboard.received() if name == "ACK"}
            first = {}
            for _, name, fields, at in self.board.softboard.host_frames[self._since:]:
                if fields.get("cmd_id") is not None:
                    first.setdefault(fields["cmd_id"], (name, at))
        return [(name, results.get(number), round((began + at / 1e6 - self.off) * 1000)) for number, (name, at) in first.items()]

    def is_limp(self) -> bool:
        with self.board.held():
            return self.board.softboard.view()["torque_mask"] == 0


@pytest.mark.parametrize("late_s", (0.0, 0.002, 0.011, 0.05))
def test_who_lets_go_between_the_last_look_and_the_torque_on_keeps_a_limp_arm(monkeypatch, late_s):
    """The board had the „off“, and 11 ms behind it the torque-on: stiff for 30 ms in the hand of who had just loosened it."""
    with Meets(monkeypatch) as meets:
        energise = meets.adapter.energise

        def behind_the_off(*given):
            letting_go = threading.Thread(target=meets.lets_go)
            letting_go.start()
            letting_go.join()
            time.sleep(late_s)
            return energise(*given)
        meets.adapter.energise = behind_the_off
        meets.rig.activate()
        time.sleep(0.5)
        orders = [name for name, *_ in meets.orders()]       # and the stop that is due: the card says that the robot is not activated
        assert orders[0] == "TORQUE_OFF" and set(orders[1:]) <= {"STOP"} and meets.is_limp()
        assert meets.rig.states[-1]["state"] == "idle"


class StandsStill:
    """A connection whose next ``method`` of the wanted kind takes a second longer."""

    def __init__(self, real, method: str, wanted=lambda *_: True) -> None:
        self._real, self._method, self._wanted, self.began = real, method, wanted, threading.Event()

    def __getattr__(self, name: str):
        real = getattr(self._real, name)
        if name != self._method:
            return real

        def slow(*given):
            if not self.began.is_set() and self._wanted(*given):
                self.began.set()
                time.sleep(1.0)
            return real(*given)
        return slow


@pytest.mark.parametrize("where", ("the torque-on's own write", "an arm link that reads nothing"))
def test_an_off_behind_a_torque_on_that_hangs_waits_for_nothing_and_is_the_next_the_board_hears(monkeypatch, where):
    from edubotics_armlink import ipc

    with Meets(monkeypatch) as meets:
        client = meets.adapter._client
        if where == "the torque-on's own write":
            hangs = client._conn = StandsStill(client._conn, "send_bytes", lambda body: _asks_for(body, ipc.OPS["energise"]))
        else:
            reader = meets.board.link.reader
            hangs = reader._conn = StandsStill(reader._conn, "recv_bytes", lambda *_: True)
        press = threading.Thread(target=meets.rig.activate)
        press.start()
        assert hangs.began.wait(5.0)
        time.sleep(0.4)
        letting_go = threading.Thread(target=meets.lets_go)
        letting_go.start()
        meets.rig.until(lambda: meets.rig.bridge.power._offs == 2)
        time.sleep(0.02)
        if where == "the torque-on's own write":
            assert [_asks_for(body, ipc.OPS["torque_off"]) for body in list(client._queue)] == [True], "it has its place, and nothing before it"
        letting_go.join()
        press.join()
        time.sleep(0.3)
        orders = meets.orders()
        assert [name for name, *_ in orders if name != "ENERGISE"][0] == "TORQUE_OFF" and meets.is_limp(), orders
        stiff = [ms for name, result, ms in orders if name == "ENERGISE" and result == 0]
        off = next(ms for name, _, ms in orders if name == "TORQUE_OFF")
        assert not stiff or 0 <= off - stiff[0] <= 30, orders


def _asks_for(body: bytes, op: int) -> bool:
    from edubotics_armlink import ipc

    name, fields = ipc.decode(body)[:2]
    return name == "I_REQUEST" and fields["op"] == op
