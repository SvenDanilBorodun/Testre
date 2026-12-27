# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The app's own processes on a serial line whose far end is the emulated board, and how a step on them is judged
(``test_whole_chain.py``).

``Chain`` is one attempt: a new board, a line, and what the test starts on it, ``starts()`` the whole station with its page or
``with_a_leader()`` the arm link alone with the engine's client. ``step`` runs a test on it.

**Two kinds of failure.** ``Chain.fact`` is for what no slow computer can bring about: an order in the container's one clock, a
place an arm was sent to, a time by the board's own clock. It is final, so whoever writes one asks first what it says when every wait
before it took a minute. Everything else may be patience that ran out: the step is begun again on a new board, twice at
most, but only when a witness speaks of the very thing that was under way (``Chain.excuse``). Each time it is a warning at the run,
and more than ``STEPS_AGAIN`` steps that needed it are red: a board that fails now and then must not look like a slow computer."""

from __future__ import annotations

import collections
import contextlib
import hashlib
import inspect
import json
import os
from pathlib import Path
import sys
import threading
import time
import types

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1])]
import emulated_board  # noqa: E402
import family  # noqa: E402
import robot_stand  # noqa: E402
import test_arm_link_on_a_serial_line as serial  # noqa: E402
from edubotics_boardproto import convert  # noqa: E402
from edubotics_devboard import feetech_sim, serial_line  # noqa: E402
from emulated_board import CODE, TORQUE  # noqa: E402
from real_tier import Page  # noqa: E402

LIES = (0.9, 1.3, 1.15, 0.5, 0.3, 0.2)         # no two joints alike, so that two that are swapped show
HOME = emulated_board.ticks((0.0, 0.64, 0.64, 0.0, 0.0, 0.9))
ALL = 0x3F
WITHIN_S = 60.0                  # an environment starts within 10 s on a workstation at load 40
REPEATS = 2                      # as ``qemu_board.py``
STEPS_AGAIN = 2                  # of all steps of a run; on GitHub none of thirteen needed it the first time (2026-12-25)
STARVED_S = 0.25                 # of the second the board waits for a heartbeat, for which the app has five in that time
ACTIVE_DE = "Der Roboter ist aktiv."      # and that it is at HOME: else the card says „active“ with a warning
PRESSES, PAUSE_S = 5, 1.0        # as ``qemu_board.energised``; a hand is that slow, and late answers come in spells


class Fact(AssertionError):
    """Wrong however slow this computer is."""


class Starved:
    """How long at once a thread of ours stood ready and did not run, by Linux' own count, as ``qemu_board.py`` asks it for the
    emulator. Elsewhere nobody counts, and nothing is excused."""

    def __init__(self) -> None:
        self._seen: list = []                                # (this computer's clock when it was seen, for how long)
        self._over = threading.Event()
        self._thread = threading.Thread(target=self._watches, daemon=True, name="starved")
        self._thread.start()

    def _watches(self) -> None:
        before: dict = {}
        while sys.platform == "linux" and not self._over.wait(0.1):
            now = {}
            for pid in [os.getpid(), *(process.pid for process in family.started_by(os.getpid()))]:
                with contextlib.suppress(OSError):
                    for thread in os.listdir(f"/proc/{pid}/task"):
                        with contextlib.suppress(OSError, IndexError):
                            now[thread] = int(Path(f"/proc/{pid}/task/{thread}/schedstat").read_text("ascii").split()[1]) / 1e9
            self._seen.append((time.monotonic(), max((now[thread] - before[thread] for thread in now if thread in before), default=0.0)))
            before = now

    def worst_s(self, since: float) -> float:
        return max((held for at, held in self._seen if at >= since), default=0.0)

    def close(self) -> None:
        self._over.set()
        self._thread.join(WITHIN_S)


class Chain:
    def __init__(self, which: str, folder: Path, python: Path) -> None:
        self._folder, self._python = folder, python
        self.station = self.page = self.leader = None
        self._apps: list = []
        self.ours = emulated_board.Ours() if which == "ours" else None
        self.board = emulated_board.Board(which if self.ours is None else self.ours.put(folder / "image"), LIES)
        self.line = serial_line.Line(self.board)
        self._starved = Starved()
        self._begun = collections.deque([(0.0, time.monotonic())], maxlen=2)

    def __enter__(self) -> "Chain":
        return self

    def __exit__(self, *exc) -> None:
        with contextlib.ExitStack() as over:
            over.callback(self._starved.close)
            over.callback(self.board.close)
            over.callback(self.line.close)
            for app in self._apps:
                over.push(app)
        assert self.line.failed is None, self.line.failed

    # ── the app ────────────────────────────────────────────────────────────
    def starts(self, comes_under_power: bool = True) -> Page:
        """A student clicks „Umgebung starten“, and the page is there. The arm comes under power by itself, but for one whose STOP
        key is down."""
        self._begins()
        self._folder.mkdir(exist_ok=True)
        code = serial.ARM_LINK.format(ports=[self.line.port], slow=None, slow_s=0.0)
        self.station = robot_stand.Station(self._folder / "anna", types.SimpleNamespace(url=None), self._python,
                                           shared=self._folder / "kit", ARM_LINK=code).__enter__()
        self._apps.append(self.station)
        for _ in range(PRESSES):
            before = self.board.count()["frames"]
            said = self.station.asked("POST", "/environment/start")
            if said["ok"] or not self.board.late(before):
                break
            time.sleep(PAUSE_S)
        assert said["ok"], (said, self.told())
        self.page = Page()
        self._apps.append(contextlib.closing(self.page))
        self.page.opens(f"ws://127.0.0.1:{self.station.port}/rosbridge",
                        {"Cookie": self.station._cookie, "Origin": f"http://127.0.0.1:{self.station.port}"})
        if comes_under_power:
            self.until(lambda: self.state()["torque_mask"] == ALL, "the arm under power")
        return self.page

    def with_a_leader(self) -> serial.Station:
        """The arm link alone, on both arms' lines, and the engine's client; both arms found, the follower under power."""
        self._begins()
        self.leader = feetech_sim.leader_arm(state="provisioned", present=emulated_board.ticks(LIES), clock=feetech_sim.RealClock())
        leader_line = serial_line.Line(serial_line.FeetechBus(self.leader))
        self._apps.append(contextlib.closing(leader_line))
        link = serial.Station([self.line.port, leader_line.port])
        self._apps.append(contextlib.closing(link))
        link.meets().until(lambda: link.links[-1][:2] == ("ok", "ok"), "both arms")
        for _ in range(PRESSES):
            before = self.board.count()["frames"]
            if (answer := link.client.energise()).ok or not self.board.late(before):
                break
            time.sleep(PAUSE_S)
        assert answer.ok, answer
        return link

    def without_a_leader(self) -> serial.Station:
        """The arm link alone and the engine's client; the follower found, limp."""
        self._begins()
        link = serial.Station([self.line.port])
        self._apps.append(contextlib.closing(link))
        link.meets().until(lambda: link.links[-1][0] == "ok", "the arm")
        return link

    def updates(self, link: serial.Station, build: int):
        """The app's own update to ``build``, signed for this board; its result. Behind the REBOOT, once the board has said yes to it, its
        power goes and comes back: this emulator does not start again by itself (``qemu_serve.py``)."""
        image, steps, done = self.ours.signed(build), [], []
        threading.Thread(target=lambda: done.append(link.client.firmware_update(
            image, hashlib.sha256(image).digest(), build, lambda *so_far: steps.append(so_far))), daemon=True, name="update").start()

        def restarts():
            asked = {fields["cmd_id"] for _, _, fields in self.heard("REBOOT")}
            return asked and [answer for _, _, answer, _ in self.board.told("frames", 0, ["ACK"]) if answer["cmd_id"] in asked]
        while not (done or restarts()):
            before = len(steps)
            self.until(lambda: done or restarts() or len(steps) > before, "the update goes on")      # noqa: B023 - asked at once
        if not done:
            self.board.off_and_on()
            self.until(lambda: done, "the new firmware, confirmed")
        return done[0]

    def lead(self, joint: int, by: float) -> None:
        """Somebody turns a joint of the leader."""
        self.leader.servos[joint].p += by * convert.JOINT_SIGNS[joint] / convert.spec.RAD_PER_TICK

    def process(self, module: str):
        """The station's own child of that name; only looked at and halted, never asked."""
        import psutil

        (found,) = [process for process in family.started_by(self.station.process.pid, itself=True)
                    if module in family.command_of(process)]
        return psutil.Process(found.pid)

    def does(self, service: str, **args) -> dict:
        """A press on the page. A servo that answered this very press too late is no answer of the app's: it is pressed again,
        as the card asks for."""
        self._begins()
        for _ in range(PRESSES):
            before = self.board.count()["frames"]
            said = self.page.call(service, **args)
            if said["success"] or not self.board.late(before):
                break
            time.sleep(PAUSE_S)
        return said

    def sets_out_for_home(self, done: float = 0.07) -> None:
        """The same press, and that part of the way is ``done``: one path of three seconds, the longest there is."""
        assert self.does("/edubotics/activate")["success"]
        begins = emulated_board.ticks(LIES)[0]
        self.until(lambda: self.state()["goal"][0] < begins - done * (begins - HOME[0]), "it is on its way home")

    def activates(self) -> None:
        """The student presses „Roboter aktivieren“, and the arm is at HOME."""
        before = len(self.page.cards())
        said = self.does("/edubotics/activate")
        assert said["success"], said

        def ended():
            """The first card behind the last „wird aktiviert“ since the press."""
            states = [card["state"] for card in self.page.cards()[before:]]
            return "activating" in states and states[-1] != "activating" and self.page.cards()[-1]
        card = self.until(ended, "the activation's end")
        assert card["state"] == "active" and card["message"] == ACTIVE_DE, (card, self.told())
        self.until(lambda: self.state()["goal"] == HOME, "the arm at HOME")

    def jogs(self, delta: float, duration_s: float, joint: int = 0) -> str:
        """The page's hand control turns a joint, and the arm is on its way: the question's number, for its answer. Pressed again
        as in ``does``."""
        self._begins()
        for _ in range(PRESSES):
            before, begins = self.board.count()["frames"], self.state()["goal"][joint]
            jog = self.page.ask("/workshop/jog", mode="joint", index=joint, delta=delta, duration_s=duration_s)
            self.until(lambda: jog in self.page.answers or abs(self.state()["goal"][joint] - begins) > 40, "it is on its way")
            if jog not in self.page.answers or not self.board.late(before):
                break
            time.sleep(PAUSE_S)
        assert jog not in self.page.answers, self.page.answers[jog]
        return jog

    def plays(self) -> None:
        """A recorded movement of 20 s: joint 1 goes to 1.0 rad and back, at 0.3 rad/s, as the page plays it back."""
        points = [[1.0 - abs(1.0 - 0.03 * k % 2.0), 0.64, 0.64, 0.0, 0.0, 0.9, round(0.1 * k, 2)] for k in range(201)]
        begins = self.state()["goal"][0]
        said = self.does("/workshop/replay", name="", speed=1.0, points_json=json.dumps({"fps": 25, "points": points}))
        assert said["success"], said
        self.until(lambda: abs(self.state()["goal"][0] - begins) > 200, "the recorded movement")

    def lasts(self, seconds: float) -> None:
        """So long by the board's own clock."""
        begins = self.state()["board_us"]
        self.until(lambda: self.state()["board_us"] - begins >= seconds * 1e6, f"{seconds} s of the board")

    # ── what the board says ────────────────────────────────────────────────
    def states(self, since: int = 0) -> list:
        """``[(container s, STATE)]``."""
        return [(at, fields) for at, _, fields, _ in self.board.told("frames", since, ["STATE"])]

    def state(self) -> dict:
        since = self.board.count()["frames"]
        return self._until(lambda: self.states(since), "the board says how it is")[-1][1]

    def stands(self) -> list:
        """Where the servos are, asked themselves."""
        return [self.board.ask_servo(sid, "present") for sid in range(1, 7)]

    def events(self, since: int = 0) -> list:
        """``[(board µs, name)]``."""
        return [(fields["board_us"], CODE.get(fields["code"])) for _, _, fields, _ in self.board.told("frames", since, ["EVENT"])]

    def happens(self, event: str, since: int) -> int:
        """When, by the board's clock."""
        return self.until(lambda: [at for at, name in self.events(since) if name == event], event)[0]

    def heard(self, *names, since: int = 0) -> list:
        """``[(container s, name, fields)]`` of what the app sent, written down before the board had it."""
        return [(at, name, fields) for at, name, fields, _ in self.board.told("heard", since, names)]

    def board_us(self, at: float) -> int:
        """The board's time before that moment of the container: of the last STATE that was there by then. What reached the board
        after ``at`` reached it later than this."""
        return max(fields["board_us"] for when, fields in self.states() if when < at)

    def powered_since(self, since: int = 0) -> list:
        """Every servo that got power, ``[container s, servo]``; it had it before that."""
        return [[at, sid] for at, register, sid, data in self.board.written(since) if register == TORQUE and bytes.fromhex(data)[0]]

    # ── the judge ──────────────────────────────────────────────────────────
    def _begins(self) -> None:
        """Something new is under way. What failed belongs to it or to the one before, whose end it may have found."""
        self._begun.append((self.board.now(), time.monotonic()))

    def until(self, there, what: str):
        self._begins()
        return self._until(there, what)

    def _until(self, there, what: str):
        end = time.monotonic() + WITHIN_S
        while not (found := there()):
            assert time.monotonic() < end, (what, self.told())
            time.sleep(0.02)
        return found

    @staticmethod
    def fact(condition, *what) -> None:
        if not condition:
            raise Fact(*what)

    def told(self) -> str:
        events = [name for _, name in self.events()]
        answers = [CODE.get(answer["result"]) for _, _, answer, _ in self.board.told("frames", 0, ["ACK"])]
        return "\n".join([f"events {events[-12:]}", f"answers {answers[-12:]}", *map(str, [] if self.page is None else self.page.cards()[-1:]),
                          *([] if self.station is None else self.station.output[-30:])])

    def excuse(self) -> str:
        """Why this computer, and not what stands on it, may have failed the step; ``""``: it did not. A servo that was late at the
        torque-on excuses nothing of the way home."""
        container_s, here = self._begun[0]
        try:
            if (board := self.board.excuse(container_s)):
                return board
        except emulated_board.Gone:                          # what failed says it
            return ""
        if (worst_s := self._starved.worst_s(here)) >= STARVED_S:
            return f"a process of ours stood ready for {worst_s:.2f} s and did not run"
        return ""


BEGUN_AGAIN: list = []           # the steps of this run that needed it


def said_at_the_run(capsys, name: str, said: str) -> None:
    """A repeat that only the log knows is one nobody sees."""
    with capsys.disabled():
        text = f"{name}: {said}".replace("%", "%25").replace("\r", " ").replace("\n", "%0A")
        print(f"\n::warning title=A step of the whole chain was begun again::{text}", flush=True)


def step(which: str):
    """The test ``body(chain)`` on a board that runs ``which`` image."""
    def of(body):
        def test(tmp_path, product_python, record_property, capsys, **given):
            name = " ".join([body.__name__, *given.values()])
            for attempt in range(REPEATS + 1):
                with Chain(which, tmp_path / str(attempt), product_python) as chain:
                    try:
                        body(chain, **given)
                        break
                    except Fact as wrong:
                        wrong.add_note(f"This computer meanwhile: {chain.excuse() or 'no witness saw it late'}")
                        raise
                    except Exception as failed:  # noqa: BLE001 - whatever it is, a witness decides
                        excuse = chain.excuse()
                        if not excuse or attempt == REPEATS:
                            failed.add_note(f"This computer meanwhile: {excuse or 'no witness saw it late'}; begun {attempt + 1} times")
                            raise
                        said = f"{type(failed).__name__}: {str(failed)[:300]}; {excuse}"
                record_property("begun_again", said)
                said_at_the_run(capsys, name, said)
                BEGUN_AGAIN.extend([name] * (name not in BEGUN_AGAIN))       # now: a step that is expected to fail ends in its Fact
            if attempt:
                assert len(BEGUN_AGAIN) <= STEPS_AGAIN, f"too many steps needed a second board: {BEGUN_AGAIN}"
        test.__name__, test.__doc__ = body.__name__, body.__doc__
        ours, its = inspect.signature(test).parameters.values(), list(inspect.signature(body).parameters.values())[1:]
        test.__signature__ = inspect.Signature([*(one for one in ours if one.kind is not one.VAR_KEYWORD), *its])     # for ``parametrize``
        return test
    return of
