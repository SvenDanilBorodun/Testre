# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""An arm link and its arm for the tests of the bridge (spec C, C4-09): ``link_iface.ArmLink`` on one thread of its own, on
every platform, where spec B's soft board needs a C compiler. ``test_arm_bridge_link.py`` holds it and the real one to one
contract. It writes down every call with its time and its thread, answers as the board does (SPEC-B appendix protocol §5.1),
and on order differently: ``answer("energise", "read", "read")`` for the next two; ``lose("mode")``: the board does the next
one, and nobody hears of it (at once here, where the real one takes its second); ``holds_back("trajectory", 0.8)``: the board does
the next one, and its answer comes later; ``meanwhile("mode", happens)``: the next one is on its way to the board until ``happens()``
is done. An order that names another number of ``stops`` than its own is not done, as on the board; ``calls`` leaves the number out."""

from __future__ import annotations

import collections
import itertools
import math
import queue
import threading
import time
from typing import NamedTuple

from edubotics_boardproto import _generated as wire
from edubotics_boardproto import arm_spec_gen as spec
from edubotics_boardproto import codes, texts_de
from edubotics_proc.board_finding import Finding
from edubotics_robot.arm_bridge.link_iface import (REQUEST_S, STOPPED_SINCE, Answer, Event, LeaderReading, LinkState, Prepared,
                                                    Sample, Teleop)

PERIOD_S = 0.01
SEED_RAD_S = 200 * spec.RAD_PER_TICK         # how fast the torque-on pulls a joint into its window
HEARTBEAT_LIMIT_S = 1.0
HANDOVER_RAD, PREPARED_FOR_S = 0.30, 10.0       # the arm link's, for a start of the teleoperation
BRAKES_S = 0.1                               # a stop along the path, from any speed
HURRY = 1.0                                  # how many times as fast as it was told the arm travels (``bridge_rig.hurries``)
LATCHES = frozenset(wire.BITS["latch"])
EVENT_OF = {"runaway": "runaway_torque_off", "bus_fault": "bus_fault_latched"}       # every other latch's is its own name
EDGE = spec.EDGE_REFUSE_MARGIN_TICKS
WINDOW_RAD = tuple(((lo - 2048) * spec.RAD_PER_TICK, (hi - 2048) * spec.RAD_PER_TICK) for lo, hi in spec.WINDOWS)
PARAMETERS = {"collision": {"joints": "2"}, "runaway_torque_off": {"joint": 2}, "tracking_stop": {"joint": 2},
              "servo_torque_lost": {"ids": [2]}, "servo_torque_unexpected": {"ids": [2]},
              "bus_fault_latched": {"missing": [2]}, "edge": {"offenders": [[2, 4090]]}, "read": {"missing": [2]},
              "wrongway": {"offenders": [[2, 12, 4090, 0]]}, "read_after_energise": {"missing": [2]},
              "unknown_joints": {"names": ["a"]}, "leader_out_of_range": {"joint": 2}, "leader_fingerprint": {"sid": 12},
              "status_bits": {"sid": 2, "error": 0x20}, "health_warn": {"kind": "temperature", "sid": 2, "temp": 61},
              "fw_note": {"resolution": [(2, 3)]}, "missing": {"missing": [2]}, "model": {"wrong": [[2, 1]]},
              "read_failed": {"sid": 2}, "mode": {"sid": 2, "mode": 1}, "phase": {"sid": 2},
              "window": {"sid": 2, "lo": 0, "hi": 1, "lo_exp": 2, "hi_exp": 3},
              "band": {"sid": 2, "present": 1, "lo_exp": 2, "hi_exp": 3}, "edge_at_boot": {"offenders": [[2, 4090]]},
              "extra_ids_present": {"ids": [7]}, "torque_limit_ram": {"sid": 12, "read": 5},
              **{name: {"sid": 2, "reg": 16, "read": 1, "expected": 2} for name in (
                  "max_torque", "protection_current", "overload_torque", "return_delay", "response_level")}}


def sentence(code: str) -> str:
    """Spec B's sentence of any code, with parameters where it takes some; empty for what is never shown."""
    if code == "ok" or not codes.BY_NAME[code].displayed:
        return ""
    return texts_de.sentence(code, **PARAMETERS.get(code, {}))


class Call(NamedTuple):
    at: float
    thread: str
    what: str
    given: tuple


class FakeLink:
    def __init__(self, pose=(0.0, 0.9, 0.9, 0.0, 0.0, 0.3), *, state: str = "limp", leader: bool = False,
                 verdict: str = "ok", connects: str = "ok") -> None:
        self.on_sample = self.on_event = self.on_link_state = self.on_leader = self.on_teleop_state = None
        self.hand = lambda _now: tuple(pose)  # where the leader is, and how long it takes to say so
        self.answer_takes_s, self.leader_misses_a_servo = 0.002, False
        self._teleop, self._teleop_said = "off", ("off", "ok")
        self._prepared_at = float("-inf")
        self.position = list(pose)            # what its servos are told
        self.hangs = (0.0,) * 6               # how far beside that it stands under power: its weight, or what is in the claw
        self.state, self.latches = state, frozenset()
        self.boot_id, self.missed = next(_BOOTS), 0
        self.stops = self.boot_id * 1000      # as the board: from a number of the start's own, one more with every latch
        self.sampling = True                  # ``False``: no whole reading comes, as with a servo that is silent
        self.gone = False
        self.one_lost_its_power = False       # five servos hold, and one does not
        self.behind_its_back = False          # the board lets go of the arm, and the servos are under power all the same
        self.one_is_held = False              # one servo of a limp arm is, by another program
        self.unread = False                   # … and nobody has read them since
        self.found = Finding(board="020000000001")       # who the board is, and what it found when the session began
        self.calls: list = []
        self._verdict, self._leader, self._connects = verdict, leader, connects
        self._orders = collections.defaultdict(collections.deque)
        self._delay = collections.defaultdict(float)
        self._lost: collections.Counter = collections.Counter()
        self._meanwhile: dict = {}
        self._late: dict = {}
        self._waiting: list = []              # (when it comes, where to, what) of an answer that is held back
        self._overtook = 0                    # what overtakes a movement that is on its way: an „off“, a stop
        self._todo: queue.Queue = queue.Queue()
        self._session = threading.Event()
        self._path, self._begun, self._braked = [], 0.0, 0.0
        self.travelled = 0.0                  # of the last way, 1.0 and more: it arrived
        self._setpoint = None
        self._heartbeat_at = None
        self.on_the_way = False               # the heartbeats leave the tier and reach no board: the arm link stands still
        self._was_silent = False
        self._heard_at = float("-inf")
        self._moved_at = time.monotonic()
        self._booted = time.monotonic()
        self._thread = threading.Thread(target=self._run, daemon=True, name="fake-link-reader")
        self._stopped = threading.Event()

    # ── what a test orders ─────────────────────────────────────────────────
    def answer(self, what: str, *codes_) -> None:
        self._orders[what].extend(codes_)

    def lose(self, what: str) -> None:
        self._lost[what] += 1

    def meanwhile(self, what: str, happens) -> None:
        self._meanwhile[what] = happens

    def holds_back(self, what: str, seconds: float) -> None:
        self._late[what] = seconds

    def delay(self, what: str, seconds: float) -> None:
        self._delay[what] = seconds

    def on_its_thread(self, function) -> None:
        """Between two of its cycles, as everything the board does by itself."""
        done = threading.Event()
        self._todo.put(lambda: (function(), done.set()))
        assert done.wait(10)

    def latch(self, name: str, event: bool = True, sample: bool = True) -> None:
        """The board latches; its event, or its sample, may be lost on the way."""
        def set_it() -> None:
            self._latch(name, event)
            if not sample:
                self.sampling = False
        self.on_its_thread(set_it)

    def say(self, code: str, latch=None) -> None:
        self.on_its_thread(lambda: self.on_event(Event(code, sentence(code), latch)))

    def restart(self, holding: bool) -> None:
        """The board restarts. One that finds its servos under power holds them and latches."""
        def begin() -> None:
            self.boot_id, self._booted = next(_BOOTS), time.monotonic()
            self.stops = self.boot_id * 1000
            self._path, self._setpoint, self.latches = [], None, frozenset()
            self.state = "hold" if holding else "limp"
            self.on_event(Event("boot"))
            if holding:
                self._latch("restart_hold", True)
        self.on_its_thread(begin)

    def teleop(self, state: str, code: str = "ok") -> None:
        """What a PREPARE, an ``on``, an ``off`` or a loss does (C5-02 asks for them); the leader is read while it lasts."""
        self.on_its_thread(lambda: self._says_teleop(state, code))

    def _says_teleop(self, state: str, code: str = "ok") -> None:
        if (state, code) != self._teleop_said:
            self._teleop, self._teleop_said = state, (state, code)
            self.on_teleop_state(Teleop(state, code, "" if code == "leader_out_of_range" else sentence(code)))

    def pull_the_leader_out(self) -> None:
        """Its USB cable: the arm link says it in this order (``link.py::_leader_lost``)."""
        def out() -> None:
            self._leader = False
            if self._teleop in ("prepared", "on"):
                self._says_teleop("lost", "leader_lost")
            self.on_event(Event("leader_lost", sentence("leader_lost")))
            self.on_link_state(LinkState("ok", "lost", "leader_lost", sentence("leader_lost")))
        self.on_its_thread(out)

    def plug_the_leader_in(self) -> None:
        def there() -> None:
            self._leader = True
            self.on_link_state(LinkState("ok", "ok", "ok"))
            self.on_event(Event("leader_ok"))
        self.on_its_thread(there)

    def link_state(self, follower: str, leader: str, code: str) -> None:
        self.on_its_thread(lambda: self.on_link_state(LinkState(follower, leader, code, sentence(code))))

    def die(self) -> None:
        """The arm link's process is gone."""
        def end() -> None:
            self.gone = True
            self.on_link_state(LinkState("absent", "absent", "armlink_gone", sentence("armlink_gone")))
        self.on_its_thread(end)

    def close(self) -> None:
        self._stopped.set()
        if self._thread.is_alive():
            self._thread.join(10)

    def asked(self, *leaving_out) -> list:
        """``(what, given)`` of every call but the heartbeats and what is named."""
        return [(call.what, call.given) for call in list(self.calls) if call.what not in ("heartbeat", "finding", *leaving_out)]

    # ── its one thread ─────────────────────────────────────────────────────
    def _run(self) -> None:
        nothing = self._stopped.wait
        while not nothing(PERIOD_S):
            while not self._todo.empty():
                self._todo.get()()
            self._answers_late()
            if not self._session.is_set() or self.gone:
                continue
            now = time.monotonic()
            self._heard_at = now
            self._move(now)
            if self._teleop in ("prepared", "on") and self.on_leader is not None:
                self._read_the_leader(now)
            if not self.sampling:
                self.missed += 1
            elif self.on_sample is not None:
                on = self.state not in ("limp", "provision_fault", "boot_probing")
                self.on_sample(Sample(now, now - self._booted, self.boot_id, self.state,
                                      on and not self.one_lost_its_power,
                                      on or self.behind_its_back or self.one_is_held or (None if self.unread else False),
                                      on and not self.one_lost_its_power or self.behind_its_back, self._beaten(now), self.latches,
                                      tuple(goal + off if on else goal for goal, off in zip(self.position, self.hangs)),
                                      (0.0,) * 6, (0.0,) * 6, self.stops, goal=tuple(self.position)))

    def _read_the_leader(self, now: float) -> None:
        asked = now - self.answer_takes_s
        position = list(self.hand(asked + self.answer_takes_s / 2))
        if self.leader_misses_a_servo:
            position[3] = math.nan
        self.on_leader(LeaderReading(asked, now, not self.leader_misses_a_servo, tuple(position)))

    def _beaten(self, now: float) -> bool:
        return self._heartbeat_at is not None and now - self._heartbeat_at < HEARTBEAT_LIMIT_S

    def _move(self, now: float) -> None:
        try:
            self._step(now)
        finally:
            self._moved_at = now

    def stands(self) -> list:
        """Where its path is at this very moment. ``position`` is from its thread's last turn, which comes late on a loaded PC."""
        gone = (time.monotonic() - self._begun) * HURRY if self.state == "moving" else 0.0
        for (t0, a), (t1, b) in itertools.pairwise(self._path if self.state == "moving" else ()):
            if t0 <= gone < t1:
                return [x + (y - x) * (gone - t0) / (t1 - t0) for x, y in zip(a, b)]
        return list(self._path[-1][1] if self.state == "moving" and gone >= self._path[-1][0] else self.position)

    def _step(self, now: float) -> None:
        silent, self._was_silent = self._was_silent or now - (self._heartbeat_at or 0.0) >= HEARTBEAT_LIMIT_S, False
        if self.state in ("moving", "stopping", "setpoint", "teleop") and silent:
            if self.state == "teleop":
                self._says_teleop("lost", "engine_silent")           # the arm link's own clock is a little ahead of the board's
            self._latch({"setpoint": "setpoint_lost", "teleop": "teleop_lost"}.get(self.state, "link_lost"), True)
        if self.state == "teleop":
            if not self.leader_misses_a_servo:
                self._read_at = now
                self.position = [min(max(q, lo), hi) for q, (lo, hi) in zip(self.hand(now), WINDOW_RAD)]
            elif now - self._read_at >= HEARTBEAT_LIMIT_S:           # the board's second watch: no setpoint came
                self._latch("teleop_lost", True)
        if self.state in ("moving", "stopping"):
            braking = min(1.0, (now - self._braked) / BRAKES_S) if self.state == "stopping" else 0.0
            gone = ((self._braked if braking else now) - self._begun + BRAKES_S * (braking - braking ** 2 / 2)) * HURRY
            self.travelled = gone / (self._path[-1][0] or PERIOD_S)
            for (t0, a), (t1, b) in itertools.pairwise(self._path):
                if t0 <= gone < t1:
                    self.position = [x + (y - x) * (gone - t0) / (t1 - t0) for x, y in zip(a, b)]
            if gone >= self._path[-1][0]:
                self.position = list(self._path[-1][1])
            if gone >= self._path[-1][0] or braking == 1.0:
                was, self.state = self.state, "hold"
                self.on_event(Event("traj_done" if was == "moving" else "stop_done"))
        elif self.state == "setpoint" and self._setpoint is not None:
            self.position = list(self._setpoint)
        elif self.state == "hold":
            step = SEED_RAD_S * (now - self._moved_at)           # by time: a loaded PC has fewer cycles in a second
            self.position = [min(max(q, min(q + step, lo)), max(q - step, hi)) if not lo <= q <= hi else q
                             for q, (lo, hi) in zip(self.position, WINDOW_RAD)]

    def _latch(self, name: str, event: bool) -> None:
        self.latches |= {name}
        self.stops += 1
        self._path, self._setpoint = [], None
        self.state = "limp" if self.state == "limp" or name in ("idle_torque_off", "runaway") else "hold"
        if self._teleop in ("prepared", "on"):
            self._says_teleop("lost", EVENT_OF.get(name, name).removesuffix("_latched"))
        if event:
            code = EVENT_OF.get(name, name)
            self.on_event(Event(code, sentence(code), name))

    # ── ``link_iface.ArmLink`` ─────────────────────────────────────────────
    def _note(self, what: str, *given) -> None:
        self.calls.append(Call(time.monotonic(), threading.current_thread().name, what, given))

    def _ask(self, what: str, given: tuple, act, knew=None, unless=lambda: False) -> Answer:
        """The answer comes on the link's own thread, or after ``REQUEST_S`` not at all. ``knew``: the stops its asker names.
        ``unless()`` is looked at as it takes its place behind what was asked before."""
        self._note(what, *given)
        if self.gone:
            return Answer(False, "armlink_gone", sentence("armlink_gone"))
        answers: queue.Queue = queue.Queue()

        def respond() -> None:
            overtaken = what == "trajectory" and self._overtook != before
            code = self._orders[what].popleft() if self._orders[what] else "overtaken" if overtaken else \
                STOPPED_SINCE if knew not in (None, self.stops) else act()
            answer = Answer(True, overtaken=code == "overtaken") if code in ("ok", "overtaken") else Answer(False, code, sentence(code))
            self._waiting.append((time.monotonic() + self._late.pop(what, 0.0), answers, what, answer))
            self._answers_late()
        time.sleep(self._delay[what])
        self._meanwhile.pop(what, lambda: None)()
        before = self._overtook                  # a stop overtakes what is on its way by now, and nothing that is asked for behind it
        if unless():
            return Answer(True, overtaken=True)
        self._todo.put(respond)
        try:
            answer = answers.get(timeout=REQUEST_S)
            if not self._lost[what]:
                return answer
            self._lost[what] -= 1
            return Answer(False, "busy", sentence("busy"))
        except queue.Empty:
            return Answer(False, "busy", sentence("busy"))

    def _answers_late(self) -> None:
        now, waiting, self._waiting = time.monotonic(), self._waiting, []
        for due, answers, what, answer in waiting:
            if due <= now:
                answers.put(answer)
            else:
                self._waiting.append((due, answers, what, answer))

    def _overtakes(self) -> None:
        """Whoever waits for a movement's answer has it: something newer came."""
        self._overtook += 1

        def tells() -> None:
            waiting, self._waiting = self._waiting, []
            for due, answers, what, answer in waiting:
                self._waiting.append((0.0, answers, what, Answer(True, overtaken=True)) if what == "trajectory" else
                                     (due, answers, what, answer))
        self._todo.put(tells)

    def connect(self, timeout_s: float) -> Answer:
        self._note("connect", timeout_s)
        self._thread.start()
        if self._connects != "ok":
            return Answer(False, self._connects, sentence(self._connects))
        self._begin()
        return Answer(True)

    def _begin(self) -> None:
        def say_who_is_there() -> None:
            self._session.set()
            self.on_link_state(LinkState("ok" if self._verdict == "ok" else "absent", "ok" if self._leader else "absent",
                                         self._verdict, sentence(self._verdict)))
            if self._verdict == "ok":
                self.on_event(Event("boot"))
            else:
                self.sampling = False
        self.on_its_thread(say_who_is_there)

    def heartbeat(self, sensor_age_s: float) -> bool:
        self._note("heartbeat", sensor_age_s)
        if self.on_the_way:
            return not self.gone
        now, before = time.monotonic(), self._heartbeat_at
        if before is not None and now - before >= HEARTBEAT_LIMIT_S:
            self._was_silent = True              # the board counted it, however soon after the gap this one comes
        self._heartbeat_at = now
        return not self.gone

    def setpoint(self, position, velocity=None, span_s: float = 0.0) -> bool:
        self._note("setpoint", list(position), velocity, span_s)
        if self.state == "setpoint":
            self._setpoint = position
        return not self.gone

    def _refusal(self):
        """Why the board starts no motion now."""
        if self.state == "provision_fault":
            return "provision_fault"
        if self.state == "limp":
            return "torque_off"
        if "collision" in self.latches:
            return "collision_latched"
        if self.latches:
            return "latched"
        if self._heartbeat_at is None or time.monotonic() - self._heartbeat_at >= HEARTBEAT_LIMIT_S:
            return "link_stale"
        return None

    def trajectory(self, joint_names, points, purpose: str, stops: int, unless=lambda: False) -> Answer:
        def begin() -> str:
            known = [name in joint_names for name in spec.JOINT_NAMES]
            if self.state == "limp":
                return "torque_off"
            if not any(known):
                return "unknown_joints"
            if not all(math.isfinite(value) for t, q in points for value in (t, *q)):
                return "non_finite"
            if not points:
                return "empty_trajectory"
            if (why := self._refusal()) is not None or self.state in ("setpoint", "teleop"):
                return why or "bad_mode"
            self._path = [(t, [q[joint_names.index(name)] if there else held for name, there, held in zip(
                spec.JOINT_NAMES, known, self.position)]) for t, q in points]
            self._begun, self.state = time.monotonic(), "moving"
            return "ok"
        return self._ask("trajectory", (list(joint_names), [(t, list(q)) for t, q in points], purpose), begin, stops, unless)

    def stop_on_path(self) -> Answer:
        self._overtakes()

        def brake() -> str:
            self._leads_no_more()
            if self.state == "limp":
                return "torque_off"
            if self.state == "moving":
                self.state, self._braked = "stopping", time.monotonic()
            elif self.state == "setpoint":
                self.state, self._setpoint = "hold", None
            return "ok"
        return self._ask("stop_on_path", (), brake)

    def mode(self, name: str, stops) -> Answer:
        def switch() -> str:
            if name == "hold":
                if self.state == "limp":
                    return "torque_off"
                self.state, self._path = "hold", []
                return "ok"
            if (why := self._refusal()) is not None or self.state != "hold":
                return why or "bad_mode"
            self.state, self._setpoint = "setpoint", None
            return "ok"
        return self._ask("mode", (name,), switch, None if name == "hold" else stops)

    def energise(self, stops: int, unless=lambda: False) -> Answer:
        def energise() -> str:
            if self.state == "provision_fault":
                return "provision_fault"
            if self.state in ("setpoint", "teleop"):
                return "bad_mode"
            if self.state == "limp" and any(not EDGE <= 2048 + round(q / spec.RAD_PER_TICK) < spec.TICKS_PER_REV - EDGE
                                            for q in self.position):
                return "edge"
            self.latches -= {"runaway", "servo_torque_lost", "idle_torque_off"}
            self.state, self._path, self.one_lost_its_power = "hold", [], False
            return "ok"
        return self._ask("energise", (), energise, stops, unless)

    def torque_off(self) -> Answer:
        self._overtakes()

        def let_go() -> str:
            self._leads_no_more()
            self.state, self._path = "limp", []
            return "ok"
        return self._ask("torque_off", (), let_go)

    def teleop_prepare(self) -> Prepared:
        there = None

        def prepare() -> str:
            nonlocal there
            if not self._leader:
                return "leader_absent"
            if self._teleop == "on":
                return "bad_mode"
            self._prepared_at = time.monotonic()
            there = tuple(self.hand(self._prepared_at))
            self._says_teleop("prepared")
            return "ok"
        answer = self._ask("teleop_prepare", (), prepare)
        return Prepared(answer, there) if answer.ok else Prepared(answer)

    def teleop_on(self, stops: int) -> Answer:
        def begin() -> str:
            now = time.monotonic()
            if self._teleop == "on":
                return "ok"
            if not self._leader:
                return "leader_absent"
            if now - self._prepared_at > PREPARED_FOR_S or self._teleop != "prepared":
                return "teleop_prepare_stale"
            if max(abs(a - b) for a, b in zip(self.position, self.hand(now))) > HANDOVER_RAD:
                return "teleop_not_synced"
            if self.state == "limp":
                return "torque_off"
            if (why := self._refusal()) is not None or self.state != "hold":
                return why or "bad_mode"
            self.state, self._read_at = "teleop", now
            self._says_teleop("on")
            return "ok"
        return self._ask("teleop_on", (), begin, stops)

    def teleop_off(self) -> Answer:
        self._overtakes()

        def end() -> str:
            self._leads_no_more()
            return "ok"
        return self._ask("teleop_off", (), end)

    def _leads_no_more(self) -> None:
        if self.state == "teleop":
            self.state = "hold"
        if self._teleop in ("prepared", "on"):
            self._says_teleop("off")

    def clear_latch(self, keys, stops: int) -> Answer:
        def clear() -> str:
            assert set(keys) <= LATCHES - {"bus_fault"}, "no key of spec B's"
            self.latches -= set(keys)
            return "ok"
        return self._ask("clear_latch", (tuple(sorted(keys)),), clear, stops)

    def finding(self) -> Finding:
        self._note("finding")
        return self.found

    def latch_sentence(self, latch: str) -> str:
        code = EVENT_OF.get(latch, latch)
        return sentence(code) if code not in PARAMETERS else sentence("latched")

    def stopped_sentence(self) -> str:
        return sentence(STOPPED_SINCE)

    def heard_at(self) -> float:
        return self._heard_at

    def partial_samples(self) -> int:
        return self.missed


_BOOTS = itertools.count(1001)
