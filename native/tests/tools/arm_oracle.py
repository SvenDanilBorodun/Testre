# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""An arm, its board and a robot tier that know nothing of the station, and the REAL ``Supervisor`` and ``KitState``
beside them (spec C, C4-08b). Asked every second: can the arm fall on a hand while no page says so, or does a page warn of an arm that somebody
holds, or that lies limp?

The board is spec B's and the owner's decision alone (§8.5; ``D-20261223-idle-count-survives-restarts``): it lets go 300 s
after the later of the last heartbeat and the last torque-on, by a clock that goes on while the PC sleeps, and up to 5.3 %
later when it restarted meanwhile. The tier does what the contract in ``arm_watch.py`` asks of it, written here from the
contract's words and not from the station's code. What is true is read off the two; what the station says, as ``/status`` puts
it together. A station ends as well, in every way it can, and the next one, another account's, begins with nothing but the
robot's lock, a real file. No thread, no process, one clock. The idea is the independent check's (its ``arm_walk.py``, 2026-12-24).

    python native/tests/tools/arm_oracle.py [steps] [seed]
"""

from __future__ import annotations

import collections
from concurrent.futures import Future
from pathlib import Path
import os
import random
import sys
import tempfile
import types

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "engine"))
from edubotics_station import arm_watch, kit_state, policy, robot_env, supervisor as s  # noqa: E402

BOARD_LETS_GO_S, LATER_AFTER_A_RESTART = 300.0, 1 / 0.95
SAYS_EVERY_S = 5.0                     # the contract's words: at least this often
TOLD_WITHIN_S = 31.0                   # a silence is told by then: the arm still has more than four minutes
LIMP_AND_WARNED_S = 32.0               # the sentence outlives the shortest time of the board, for the longest one's sake
ASKED_EVERY_S = 7                      # the lock's file, while nobody has the robot: reading it is what takes the time here
FAULTS = ("cable", "tier hangs", "lane hangs", "words lost", "sleep", "board restarts", "station dies", "station leaves",
          "station fails", "blind", "blocked")
HAND_OVERS = (("station dies", "blind"), ("station leaves", "blind", "tier hangs"), ("station fails", "blind", "tier hangs"))


class Quiet:
    def __getattr__(self, name):
        return lambda *given, **more: None


class Log(Quiet):
    """Quiet, but for what the supervisor failed on by itself: a world in which nothing starts has nothing to judge."""

    def error(self, line: str) -> None:
        assert not line.startswith("the supervisor "), line


class Board:
    def __init__(self) -> None:
        self.powered, self.since, self.takes, self.plugged = False, float("-inf"), 1.0, True

    def let_go_at(self) -> float:
        return self.since + BOARD_LETS_GO_S * self.takes


class Tier:
    """One robot tier with its arm link: the contract's half of it."""

    def __init__(self, number: int) -> None:
        self.number, self.link, self.connected, self.ready, self.told_to_end = number, True, False, False, False
        self.hangs = self.lane_hangs = self.mute = False
        self.last_beat = float("-inf")
        self.said = None
        self.said_at = float("-inf")


class World:
    def __init__(self, dice: random.Random, faults: tuple) -> None:
        self.dice, self.faults = dice, faults
        self.now, self.board, self.log = 1000.0, Board(), collections.deque(maxlen=14)
        self.wrong: list = []
        self.pair_over = self.woke = self.unheard = float("-inf")
        self.unsaid = False                      # it began to hold the arm and died before its next word was due
        self.held_s = self.alone_s = 0           # of an arm under power: without them there was nothing to judge
        self._modules = s, arm_watch, kit_state
        self._real = [(module, module.time, module._LOGGER) for module in self._modules]
        for module in self._modules:
            module._LOGGER = Log()
            module.time = types.SimpleNamespace(monotonic=lambda: self.now, sleep=lambda _: None, time=lambda: 1.8e9 + self.now)
        self._folder, self.accounts, self.kit = tempfile.TemporaryDirectory(), 0, None
        self.station_starts()

    def close(self) -> None:
        self.kit.release()
        self._folder.cleanup()
        for module, time, logger in self._real:
            module.time, module._LOGGER = time, logger

    # ── the real supervisor, without a thread or a process ─────────────────
    def station_starts(self) -> None:
        self.tier, self.looks, self.prepares = None, False, None
        self.accounts += 1
        self.kit = kit = kit_state.KitState(Path(self._folder.name), False, policy.Account(f"S-1-5-21-1-{self.accounts}", "x"))
        place = Quiet()                          # whatever else a station asks its PC is nobody's here
        place.take, place.let_go, place.environment = kit.take, kit.release, dict
        self.station = station = s.Supervisor(Quiet(), place, Quiet(), arm=kit.arm, arm_link=object())
        station._clock, station._let_go = types.SimpleNamespace(now=lambda: self.now), kit.release
        station._DOES = {**station._DOES, s.LOOK: lambda _: setattr(self, "looks", True), s.KILL_LOOK: lambda _: None,
                         s.PREPARE: lambda me: setattr(self, "prepares", (me._machine.number, me._use)), s.DONE: lambda _: None,
                         s.START_PAIR: lambda _, *given: self.pair_starts(*given), s.STOP_TIER: lambda _: self.tier_is_told(), s.KILL_TIER: lambda _: self.tier_ends(),
                         s.KILL_ARM_LINK: lambda _: self.link_ends()}
        station._step(station._machine.boot)

    def station_ends(self, how: str) -> None:
        """Until then no page is open, so nothing is judged. Its children end with it."""
        if how == "station leaves":
            self.station._step(self.station._machine.leave, self.dice.choice([s.ORDERLY, s.SESSION_END]))
            asked = self.now
            while self.station.phase is not s.GONE:
                assert self.now - asked < 10 * s.STATION_PARENT_GONE_BUDGET_S, self.station.phase
                self.second(judged=False)
        if how != "station dies":
            self.kit.release()                   # ``__main__``, on every way out of ``_run``
        elif self.kit.holds:
            os.close(self.kit._held)
        self.pair_over = self.now
        self.station_starts()

    def says(self) -> str:
        left_s = self.kit.arm_left_s()
        return self.station.arm_is_alone if left_s is None else arm_watch.ALONE if left_s else ""

    def spawned(self, name, number, *given, **more):
        if "blocked" in self.faults and self.dice.random() < 0.3:
            raise OSError("a scanner")
        self.station._children[name] = child = types.SimpleNamespace(
            number=number, name=name, process=types.SimpleNamespace(pid=1), tell=Quiet().tell, kill=Quiet().kill)
        return child

    def pair_starts(self, *given) -> None:
        station, end = self.station, types.SimpleNamespace(number=1, close=lambda: None)
        station._spawn, station._arm_link = self.spawned, types.SimpleNamespace(argv=lambda _: [])
        station._tier, station._prepared = (lambda *_: []), s.Prepared({}, robot_env.cameras_of(kit_state.Kit([], "legacy", False, "")))
        real = s.channel, s.multiprocessing
        s.channel = types.SimpleNamespace(ChildEnd=lambda _: end, pair=lambda: (end, end))
        s.multiprocessing = types.SimpleNamespace(Pipe=lambda duplex: (1, 2))
        self.tier = Tier(station._machine.number)
        try:
            s.Supervisor._start_pair(station, *given)
        finally:
            s.channel, s.multiprocessing = real
        self.tier.link = s.ARM_LINK in station._children
        if s.ROBOT_TIER not in station._children:
            self.tier.hangs = self.tier.mute = True          # there is none

    def lives(self) -> bool:
        return self.tier is not None and s.ROBOT_TIER in self.station._children

    def settle(self) -> None:
        station = self.station
        for _ in range(40):
            if not station._events.empty():
                station._events.get()()
                continue
            before = station._machine.phase, station._machine.deadline
            station._due()
            if station._events.empty() and before == (station._machine.phase, station._machine.deadline):
                return

    # ── what the tier does by itself ───────────────────────────────────────
    def beats(self) -> bool:
        """Whether a heartbeat reaches the board now."""
        tier = self.tier
        return self.lives() and tier.ready and tier.link and self.board.plugged and not (
            tier.hangs or tier.lane_hangs or tier.told_to_end)

    def tier_says(self, torqued=...) -> None:
        tier = self.tier
        if not self.lives() or tier.hangs or tier.mute or not tier.connected:
            return
        sees = tier.link and self.board.plugged
        if torqued is ...:
            torqued = self.board.powered if sees else None
        said = {"held": self.now - tier.last_beat <= 1.0 and sees, "torqued": torqued, "follower_state": "ok" if sees else "absent",
                "follower_code": "ok" if sees else "no_board"}
        if said != tier.said or self.now - tier.said_at >= SAYS_EVERY_S:
            tier.said, tier.said_at = said, self.now
            child = self.station._children[s.ROBOT_TIER]
            self.station._heard(s.ROBOT_TIER, child, "arm_state", {"event": "arm_state", **said})

    def tier_is_told(self) -> None:
        if self.tier is not None:
            self.tier.told_to_end = True

    def tier_ends(self) -> None:
        self.child_ends(s.ROBOT_TIER)

    def link_ends(self) -> None:
        self.child_ends(s.ARM_LINK)

    def child_ends(self, name: str) -> None:
        if (child := self.station._children.pop(name, None)) is not None:
            if name is s.ROBOT_TIER and self.tier.said:
                self.unsaid = not self.tier.said["held"] and self.tier.last_beat > self.tier.said_at >= self.now - SAYS_EVERY_S
            if name is s.ARM_LINK and self.tier is not None:
                self.tier.link = False
            self.pair_over = self.now
            self.station._post(self.station._machine.ended, name, child.number)

    # ── a second, and what must be true in it ──────────────────────────────
    def second(self, asleep: bool = False, judged: bool = True) -> None:
        self.now += 1.0
        if self.beats() and not asleep:
            self.tier.last_beat = self.board.since = self.now
            self.board.takes = 1.0
        if self.board.powered and self.now >= self.board.let_go_at():
            self.board.powered = False
        if not asleep:
            self.settle()
            self.tier_says()
            self.settle()
            if judged and (self.kit.holds or self.now % ASKED_EVERY_S == 0):
                self.judge()

    def judge(self) -> None:
        says, station = self.says(), self.station
        held = self.beats()
        self.held_s += held and self.board.powered
        alone_s = self.now - max(self.board.since, self.tier.last_beat if self.tier else float("-inf"))
        self.alone_s += self.board.powered and not held and alone_s > TOLD_WITHIN_S
        if self.board.powered and not held and not says and not station.stuck and alone_s > TOLD_WITHIN_S and not self.unsaid:
            self.wrong.append(("SILENT", f"nobody holds the arm for {alone_s:.0f} s, it falls in "
                                         f"{self.board.let_go_at() - self.now:.0f} s, and no page says so ({station.phase})"))
        heard = self.lives() and self.tier.said is not None and self.now - self.tier.said_at <= SAYS_EVERY_S + 1
        if says and held and heard and self.tier.said["held"]:
            self.wrong.append(("FALSE", f"somebody holds the arm, and a page says {says!r} ({station.phase})"))
        if says and not self.board.powered and not self.mystery():
            # The arm link may hold on a moment longer than its tier; a tier that slept with the PC speaks within its rhythm,
            # and when nobody had heard yet that it holds nothing, nobody knows what the sleep took of the board's time.
            limp_s = self.now - max(self.board.let_go_at(), self.limp_since, self.pair_over + BOARD_LETS_GO_S,
                                    self.woke + SAYS_EVERY_S, self.unheard + BOARD_LETS_GO_S)
            if limp_s > LIMP_AND_WARNED_S:
                self.wrong.append(("LIMP", f"the arm is limp for {limp_s:.0f} s, and a page says {says!r} ({station.phase})"))
        if self.board.powered:
            self.limp_since = self.now

    limp_since = float("-inf")

    def mystery(self) -> bool:
        """Whether something happened of which the station cannot know how it ended: then it may say too much."""
        tier = self.tier
        return bool(set(self.faults) & {"blind", "words lost", "tier hangs", "station dies", "board restarts"}) or (
            self.lives() and (tier.hangs or tier.mute))

    # ── what happens to them ───────────────────────────────────────────────
    def step(self) -> None:
        dice, station, tier = self.dice, self.station, self.tier
        can = ["time"] * 5 + ["start", "stop", "look"]
        can += ["looked"] * 8 * self.looks + ["prepared"] * 8 * (self.prepares is not None)
        if self.lives():
            can += ["connected"] * 8 * (not tier.connected) + ["ready"] * 6 * (tier.connected and not tier.ready)
            can += ["tier ends"] * (8 if tier.told_to_end else 1)
            if tier.ready and tier.link and self.board.plugged and not tier.hangs and not tier.told_to_end:
                can += ["torque on"] * 4 * (not self.board.powered) + ["torque off"] * self.board.powered
        elif s.ARM_LINK in station._children:
            can += ["link ends"] * 8
        if s.ARM_LINK in station._children and self.lives():
            can += ["link ends"]
        happen = [fault for fault in self.faults if fault not in ("blind", "blocked")
                  and (not fault.startswith("station ") or self.board.powered or dice.random() < 0.1)]        # what it leaves counts
        can += [dice.choice(happen)] if happen else []
        can += ["cable"] * 3 * (not self.board.plugged)          # somebody puts it back
        what = dice.choice(can)
        self.log.append((round(self.now), what, station.phase, self.says()))
        if what == "time":
            for _ in range(dice.choice([1, 3, 12, 40, 150, 340])):
                self.second()
        elif what in ("start", "stop", "look"):
            station._asked(what, Future())
        elif what == "looked":
            self.looks = False
            sees = self.board.plugged and "blind" not in self.faults
            found = s.Verdict("ok" if self.board.plugged else "no_board", torqued=self.board.powered if sees else None)
            station._ask_the_arm_link = lambda over: found
            station._arm_link = types.SimpleNamespace()
            station._look_at_the_arms(None, station._use)
        elif what == "prepared":
            (number, use), self.prepares = self.prepares, None
            self.kit.take(use)                   # a start whose look is a moment old goes without one
            if use != station._use or station._machine.phase is s.DOWN:              # nobody waited for it any more
                self.kit.release(use)
            station._step(station._machine.prepared, number, True)
        elif what == "connected":
            tier.connected = True
        elif what == "ready":
            tier.ready = True
            station._told(s.ROBOT_TIER, station._children[s.ROBOT_TIER], "ready", {"event": "ready"})
        elif what == "torque on" and self.beats() and tier.said and tier.said["held"]:       # nobody powers an arm nobody holds
            self.tier_says(torqued=True)                     # before, never after, and not without a station that heard it
            if not tier.mute:
                self.board.powered, self.board.since = True, self.now
        elif what == "torque off":
            self.board.powered = False
        elif what == "tier ends":
            self.tier_ends()
        elif what == "link ends":
            self.link_ends()
        elif what == "cable":
            self.board.plugged = not self.board.plugged
        elif what == "tier hangs" and self.lives():
            tier.hangs = True
        elif what == "lane hangs" and self.lives():
            tier.lane_hangs = not tier.lane_hangs
        elif what == "words lost" and self.lives():
            tier.mute = True
        elif what == "sleep":
            unheard = self.lives() and tier.said and tier.said["held"] and not self.beats()
            for _ in range(dice.choice([20, 60, 200, 299, 400, 4000])):
                self.second(asleep=True)
            self.woke, self.unheard = self.now, self.now if unheard else self.unheard
        elif what == "board restarts" and not self.beats():
            self.board.takes = LATER_AFTER_A_RESTART
        elif what.startswith("station "):
            self.station_ends(what)
        self.settle()
        self.judge()


def walk(faults: tuple, steps: int, seed: int) -> dict:
    """``{kind: (how often, the events before the first, what)}`` for ``steps`` random events, a new world every 300, each with
    at most three of the ``faults``: with all of them at once no arm is ever held."""
    def new(number: int) -> World:
        dice = random.Random(seed * 100_003 + number)
        return World(dice, tuple(dice.sample(faults, min(3, len(faults)))))
    found, held_s, alone_s = {}, 0, 0
    world = new(0)
    try:
        for number in range(1, steps + 1):
            world.step()
            for kind, what in world.wrong:
                count, how, text = found.get(kind, (0, list(world.log), what))
                found[kind] = count + 1, how, text
            world.wrong.clear()
            if number % 300 == 0:
                held_s, alone_s = held_s + world.held_s, alone_s + world.alone_s
                world.close()
                world = new(number)
    finally:
        world.close()
    assert min(held_s, alone_s) > steps / 60, f"held {held_s} s, left alone {alone_s} s in {steps} steps: that judges nothing"
    return found


if __name__ == "__main__":
    STEPS, SEED = int(sys.argv[1]) if len(sys.argv) > 1 else 6000, int(sys.argv[2]) if len(sys.argv) > 2 else 1
    for these in ((), *((fault,) for fault in FAULTS), *HAND_OVERS, tuple(FAULTS)):
        print(f"{' + '.join(these) or 'a normal lesson'}:")
        for kind, (count, how, text) in walk(these, STEPS, SEED).items():
            print(f"  {kind} {count}: {text}")
            print("     " + " > ".join(f"{what}[{phase}{'!' if says else ''}]" for _, what, phase, says in how))
