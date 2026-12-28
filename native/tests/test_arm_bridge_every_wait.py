# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Nothing is acted upon that was judged before a wait (spec C, C4-09; the class of the checks' findings B1, M1 and R1).

A press waits in many places, and twice a new one stood between a judgement and the board. No list of them is kept here:
every lock, condition, event and sleep of whoever asks is watched, and in each a hand turns a joint, the STOP key is pressed,
the student lets go of the arm, or the board restarts. What the BOARD accepts afterwards is the oracle. A wait that is added
is found by the next run."""

from __future__ import annotations

import ast
import os
from pathlib import Path
import sys
import threading
import time

import pytest

TOOLS = Path(__file__).resolve().parent / "tools"
sys.path.insert(0, str(TOOLS))
import product_path  # noqa: E402  (the app's roots)
from edubotics_boardproto import arm_spec_gen as spec  # noqa: E402

BRIDGE = product_path.REPO / "native" / "engine" / "edubotics_robot" / "arm_bridge"
START = [0.0, 1.2, 1.2, 0.0, 0.0, -0.03]         # clear of the tower; the claw squeezed shut, so there is a pull-in
LEADER = [0.3, 1.2, 1.2, 0.0, 0.0, 0.3]          # where a hand holds it: far enough for a way there
TURNED = (50 - spec.CENTER_TICK) * spec.RAD_PER_TICK        # joint 2, past its end: today's driver refuses it
REAL = {name: getattr(threading, name) for name in ("Lock", "Event", "Condition")}
SLEEP = time.sleep


class Watch:
    """The waits of one thread, each with the place it stands in: the innermost lines of the bridge that lead there."""

    def __init__(self) -> None:
        self.thread = None                       # whose waits count; a press's own thread joins (``follows``)
        self.places: list = []
        self.at = None                           # the place in which ``then`` happens, once
        self.then = lambda: None

    def follows(self) -> bool:
        if self.thread is None:
            return False
        me = threading.get_ident()               # not ``current_thread()``: a thread that is just being born has none yet
        return me == self.thread or getattr(threading._active.get(me), "name", "") == "activation"

    def wait(self) -> None:
        if not self.follows():
            return
        frame, place = sys._getframe(1), []
        while frame is not None:
            if Path(frame.f_code.co_filename).parent == BRIDGE:
                place.append(f"{Path(frame.f_code.co_filename).stem}.{frame.f_code.co_name}:{frame.f_lineno}")
            frame = frame.f_back
        place = " < ".join(place)
        if place and place not in self.places:
            self.places.append(place)
        if place and place == self.at:
            self.at = None
            self.then()


WATCH = Watch()


class Lock:
    """``threading.Lock`` with the watch in front, as every object of the bridge gets it."""

    def __init__(self) -> None:
        self._lock = REAL["Lock"]()
        self.release, self.locked = self._lock.release, self._lock.locked

    def acquire(self, blocking=True, timeout=-1):
        WATCH.wait()
        return self._lock.acquire(blocking, timeout)

    def __enter__(self):
        return self.acquire()

    def __exit__(self, *exc) -> None:
        self.release()


class Event(REAL["Event"]):
    def wait(self, timeout=None):
        WATCH.wait()
        return super().wait(timeout)


class Condition(REAL["Condition"]):
    def wait(self, timeout=None):
        WATCH.wait()
        return super().wait(timeout)


def sleep(seconds) -> None:
    WATCH.wait()
    SLEEP(seconds)


class Board:
    """What the stand-in board was told and accepted, in its order; and what happens to it."""

    def __init__(self, rig) -> None:
        self.rig, self.link, self.did = rig, rig.link, []
        self.fell, self.asked = None, False
        ask = self.link._ask

        def noted(what, given, act, *order):
            def acts():
                out = self.link.state == "limp" and self.link.position[1] < -2
                code = act()
                self.did.append((what, given, code, out))
                return code
            return ask(what, given, acts, *order)
        self.link._ask = noted

    def falls(self) -> None:
        """It happens on the board now: where its list ends, and whether the request for the torque was on its way by then."""
        self.fell = len(self.did)
        self.asked = any(call.what == "energise" for call in list(self.link.calls))

    def turned(self) -> None:
        def turn() -> None:
            self.falls()
            if self.link.state == "limp":
                self.link.position[1] = TURNED
        self.link.on_its_thread(turn)

    def stop(self) -> None:
        def pressed() -> None:
            self.falls()
            self.link._latch("stop_key", True)
        self.link.on_its_thread(pressed)

    def off(self) -> None:
        begun = len(self.did)
        torque_service(self.rig, False)
        self.fell = 1 + next(at for at, (name, *_) in enumerate(self.did) if at >= begun and name == "torque_off")

    def restart(self) -> None:
        self.link.on_its_thread(self.falls)
        self.link.restart(holding=self.link.state != "limp")


def story(asks: str, what: str, at, standing: bool, patch) -> tuple:
    """``(every wait there was, whether the torque was already asked for when ``what`` happened on the board, what the board
    accepted after it, the card, the board's state)``. That moment is the board's: ``what`` begins in the wait ``at``, and on a
    slow machine it reaches the board only when that wait is over and the request is out (2026-12-25)."""
    from bridge_rig import Rig, Server
    import fake_link
    from edubotics_robot.arm_bridge import driver, home

    class Planner(Server):
        def plan_guarded_glide(self, start, target) -> list:
            return [(n / 20, [a + (b - a) * n / 10 for a, b in zip(start, target)]) for n in range(1, 11)]

    for name, watched in (("Lock", Lock), ("Event", Event), ("Condition", Condition)):
        patch.setattr(threading, name, watched)
    patch.setattr(time, "sleep", sleep)
    patch.setenv("EDUBOTICS_SCENE_CAMERA_PROFILE", "tower_v1")
    patch.setattr(driver.node.build_boot_home, "__defaults__", (0.1, 50.0))
    patch.setattr(home, "CHECKED_AFTER_S", 0.15)
    WATCH.places, WATCH.thread, WATCH.at = [], None, None
    link = fake_link.FakeLink(START, leader=asks == "the leader's press")
    link.hand = lambda _now: tuple(LEADER)
    with Rig(link, asked_for=asks == "the leader's press", spins=asks != "the start", server=Planner) as rig:
        board = Board(rig)
        if asks == "the start":
            rig.bridge.heartbeat.beat()
        rig.until(lambda: rig.bridge.holds() and rig.bridge.readings.now(1.0) and rig.bridge.rows._row)
        if asks == "the leader's press":         # on a robot that is active
            rig.free()
        elif standing:
            rig.link.on_its_thread(lambda: setattr(rig.link, "latches", frozenset({"tracking_stop"})))
            rig.until(lambda: rig.bridge.readings.newest.latches)
        happens = []

        def then() -> None:
            """Beside the press, which goes on after it, or after a moment: it may hold what the word of this needs."""
            beside = threading.Thread(target=getattr(board, what), daemon=True)
            beside.start()
            happens.append(beside)
            beside.join(0.2)
        WATCH.at, WATCH.then = at, then
        ways = {"the press": lambda: rig.bridge.activation._on_request(None, Response()),
                "the leader's press": lambda: rig.bridge.teleop.enable(),
                "the torque service": lambda: torque_service(rig),
                "the start": lambda: (setattr(rig.bridge.power, "by_itself", True), rig.bridge.power.tick())}

        def asks_now() -> None:
            WATCH.thread = threading.get_ident()
            ways[asks]()
        asking = threading.Thread(target=asks_now, name="asks")
        asking.start()
        asking.join(20)
        WATCH.thread = -1                        # the next thread may get its number; a press's own goes on
        if asks == "the press":
            rig.until(lambda: rig.bridge.activation.state != "activating")
        for thread in [thread for thread in threading.enumerate() if thread.name == "activation"]:
            thread.join(10)
        for thread in happens:
            thread.join(10)
        SLEEP(0.05)
        WATCH.thread = None
        after = None if board.fell is None else board.did[board.fell:]
        return list(WATCH.places), board.asked, after, rig.bridge.activation.state, rig.link.state


class Response:
    success, message = None, ""


def torque_service(rig, on: bool = True) -> None:
    from types import SimpleNamespace

    from edubotics_robot.arm_bridge.torque import Services

    Services(rig.bridge.rail, rig.bridge.power, rig.bridge.motions, rig.bridge.events.over).on_request(SimpleNamespace(data=on), Response())


def wrong(what: str, asked: bool, after: list, card: str, state: str) -> list:
    """What the board accepted although something newer had come. ``asked``: the request for the torque was on its way to the
    board by then. What a hand or the STOP key does in that instant only the board can see (its package has it)."""
    did = [(name, given) for name, given, code, _ in after if code == "ok"]
    bad = [f"it drives: {name}" for name, _ in did if name in ("trajectory", "teleop_on")]
    if what == "turned":                         # a held arm is not turned, and its way home may go on
        return ["a joint is turned back through half a circle"] if not asked and any(
            name == "energise" and code == "ok" and out for name, _, code, out in after) else []
    if what in ("stop", "restart"):
        bad += [f"cleared: {given}" for name, given in did if name == "clear_latch"
                and {"stop": "stop_key", "restart": "restart_hold"}[what] in given[0]]
        if card == "active":
            bad.append("the card says active")
    if what == "stop" and not asked and any(name == "energise" for name, _ in did):
        bad.append("a limp arm stiffens under the STOP key")
    if what == "off" and state != "limp":
        bad.append("the arm is stiff after the student let go of it")
    return bad


WAYS = ["the press", "the leader's press", "the torque service", "the start"]


@pytest.mark.stack
@pytest.mark.parametrize("what", ["turned", "stop", "off", "restart"])
@pytest.mark.parametrize("asks", WAYS)
def test_whatever_falls_into_any_wait_is_seen_before_the_board_is_asked(asks, what, record_property):
    with pytest.MonkeyPatch.context() as patch:
        places, _, _, card, state = story(asks, "stop", None, True, patch)
    assert (card, state) in {"the press": [("active", "hold")], "the leader's press": [("active", "teleop")]}.get(
        asks, [("idle", "hold"), ("failed", "hold")]), "undisturbed"
    assert len(places) >= {"the press": 9, "the leader's press": 9}.get(asks, 4), places
    record_property("waits", len(places))
    found, missed = [], []
    for at in places:
        with pytest.MonkeyPatch.context() as patch:
            _, asked, after, card, state = story(asks, what, at, True, patch)
        if after is None:                        # the station was quicker this time, say
            missed.append(at)
        elif bad := wrong(what, asked, after, card, state):
            found.append((at, bad, after))
    assert found == [], "\n".join(map(str, found))
    assert len(missed) <= len(places) // 3, missed


# ── the source ───────────────────────────────────────────────────────────────────────────────────────────────

def calls_in(node) -> list:
    return [ast.unparse(call.func) for call in ast.walk(node) if isinstance(call, ast.Call)]


@pytest.mark.depsfree
def test_one_function_asks_for_the_torque_and_only_its_first_line_waits():
    """``Power._look_and_ask``: the reading, then what computes, then the request. Whoever puts a wait, a lock or a line to
    the station between them, or a second way beside it, is told here what that costs."""
    ways, tree = [], None
    for path in sorted(BRIDGE.glob("*.py")):
        module = ast.parse(path.read_text("utf-8"))
        for function in ast.walk(module):
            if isinstance(function, ast.FunctionDef) and any(
                    call.endswith("link.energise") or call == "self._client.energise" for call in calls_in(function)):
                ways.append((path.name, function.name))
        tree = module if path.name == "torque.py" else tree
    assert ways == [("link_adapter.py", "energise"), ("torque.py", "_look_and_ask")]
    functions = {node.name: node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)}
    first, *rest = [node for node in functions["_look_and_ask"].body if not (
        isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant))]
    assert calls_in(first) == ["self._new_reading"]
    assert [call for node in rest for call in calls_in(node)] == [
        "self._refusal", "self.has_power", "Answer", "self._generation", "self._holds", "Answer", "time.monotonic", "self._link.energise"]
    assert not [node for node in ast.walk(functions["_look_and_ask"]) if isinstance(node, (ast.With, ast.For, ast.While, ast.Try))]
    # What it calls computes: the judgement here and the driver's, the generation, and why nobody sees the arm.
    assert set(calls_in(functions["_refusal"])) == {"self.has_power", "self._unseen", "driver.look", "Answer"}
    waits = {"acquire", "wait", "wait_for", "sleep", "join", "result", "get", "put", "send", "recv", "after", "until", "tell_now"}
    bridge = {node.name: node for node in ast.walk(ast.parse((BRIDGE / "bridge.py").read_text("utf-8")))
              if isinstance(node, ast.FunctionDef)}
    look = {node.name: node for node in ast.walk(ast.parse((BRIDGE / "driver.py").read_text("utf-8")))
            if isinstance(node, ast.FunctionDef)}
    for function in (functions["_refusal"], functions["_holds"], functions["has_power"], bridge["_why_unseen"], look["look"], look["read"], look["read_u16"], look["ping"]):
        assert not [call for call in calls_in(function) if call.rpartition(".")[2] in waits], function.name
        assert not [node for node in ast.walk(function) if isinstance(node, ast.With)], function.name
    made = [ast.unparse(call) for call in ast.walk(bridge["__init__"]) if isinstance(call, ast.Call)
            and ast.unparse(call.func) == "Power"]
    assert len(made) == 1 and "lambda: self.rail.generation," in made[0] and "unseen=self._why_unseen" in made[0]


@pytest.mark.stack
def test_the_rig_sees_a_wait_that_stands_between_the_look_and_the_request(monkeypatch):
    """It would be worth nothing otherwise: the fault of the second check, put back."""
    from edubotics_robot import bootstrap

    bootstrap.install()
    from edubotics_robot.arm_bridge import torque

    def with_a_wait_again(self, since, by, anothers, offs):
        refusal = self._refusal(self._new_reading(by))
        if refusal is not None:
            return refusal, False
        if self._generation() != since:
            return torque.OVERTAKEN, False
        self._readings.after(time.monotonic(), 0.3)
        return self._link.energise(self._readings.newest.stops, lambda: self._offs != offs), True
    monkeypatch.setattr(torque.Power, "_look_and_ask", with_a_wait_again)
    monkeypatch.setitem(os.environ, "EDUBOTICS_ROBOT_TYPE", "v1_studio")
    seen = set()
    with pytest.MonkeyPatch.context() as patch:
        places = story("the press", "stop", None, True, patch)[0]
    for at in [place for place in places if "torque._try" in place]:
        for what in ("turned", "stop"):
            with pytest.MonkeyPatch.context() as patch:
                _, asked, after, card, state = story("the press", what, at, True, patch)
            seen |= {what} if after is not None and wrong(what, asked, after, card, state) else set()
    assert seen == {"turned", "stop"}
