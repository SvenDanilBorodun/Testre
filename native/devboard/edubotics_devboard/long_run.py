# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A day in the classroom: the arm link's real process and the app's client, hour after hour, on the simulated arms (dev
only, by hand; never in a pull request).

    python -m edubotics_devboard.long_run --hours 8 --seed 1 --log <file.jsonl> [--plant memory|handle|thread]

Round after round, in an order drawn from the seed: a program moves the arm, a leader leads it, a motion is stopped, the
follower's cable is out and in again, the leader's too, and nothing happens for a while. After each round one line says what
each process holds and how punctual it was. **It is judged by the trend, never by a level**: what still grows after the
warm-up, however slowly, grows all day (``growth``). ``--plant`` lets the arm link lose a little in every heartbeat's
second: a run that does not find that says nothing about the arm link either.

Three processes, so that nobody's growth passes for somebody else's: the arm link, the app's side (``--app``, the client and
nothing else), and this one with the simulated world, which writes down every packet and is emptied each round.
"""

from __future__ import annotations

import argparse
import collections
import json
import math
import multiprocessing
import random
import statistics
import sys
import threading
import time

from . import children

POSE = (0.1, 0.95, 1.05, -0.4, 0.1, 0.6)
NAMES = ["joint1", "joint2", "joint3", "joint4", "joint5", "RL_joint"]
WITHIN_S = 30.0
HEARTBEAT_S = 0.05
WARM_UP = 1 / 3                     # of the rounds: imports, pools and caches fill; two clean runs were flat after 30 rounds
# What may differ between the rounds after the warm-up without being growth. A planted 100 KB a round is found in 30 minutes.
TOLERANCE = {"memory_kb": 1024.0, "handles": 1.5, "threads": 0.5}
CERTAIN = 0.5                       # Kendall's tau: 1 = every later round holds more, 0 = no order

PLANTS = {
    "memory": "kept.append(bytearray(4096))",                    # about 100 KB a round of half a minute
    "handle": "kept.append(open(sys.executable, 'rb'))",
    "thread": "threading.Thread(target=time.sleep, args=(1e6,), daemon=True).start()",
}
PLANT = """
import threading, time
kept = []
def _plant():
    while True:
        time.sleep(1.0)
        {what}
threading.Thread(target=_plant, daemon=True).start()
"""


def growth(values, tolerance: float):
    """``(grows, by how much from the first judged round to the last, Kendall's tau)`` of one number per round. The median
    of all slopes (Theil and Sen) lets no single round decide; tau says whether it is a trend at all."""
    judged = list(values)[int(len(values) * WARM_UP):]
    pairs = [(later - earlier, j - i) for i, earlier in enumerate(judged) for j, later in enumerate(judged) if j > i]
    if not pairs:
        return False, 0.0, 0.0
    by = statistics.median(rise / run for rise, run in pairs) * (len(judged) - 1)
    tau = sum((rise > 0) - (rise < 0) for rise, _run in pairs) / len(pairs)
    return by > tolerance and tau > CERTAIN, by, tau


def holds(pid: int) -> dict:
    """What process ``pid`` of this user holds. Its memory is what it asked for and did not give back, wherever the system
    has put it: what is RESIDENT shrinks when macOS compresses idle pages and Windows trims a working set, and a planted
    leak of 7 MB in half an hour did not show in it."""
    import psutil  # noqa: PLC0415 - of the engine's lock, for the run only

    process = psutil.Process(pid)
    if sys.platform == "win32":
        memory, handles = process.memory_info().private, process.num_handles()
    elif sys.platform == "darwin":
        memory, handles = _footprint(pid), process.num_fds()
    else:
        full = process.memory_full_info()
        memory, handles = full.uss + full.swap, process.num_fds()
    times = process.cpu_times()
    return {"memory_kb": round(memory / 1024), "handles": handles, "threads": process.num_threads(),
            "cpu_s": round(times.user + times.system, 2)}


def _footprint(pid: int) -> int:
    """macOS' „physical footprint“, compressed pages at their full size (``proc_pid_rusage``; psutil has none)."""
    import ctypes  # noqa: PLC0415

    usage = (ctypes.c_uint64 * 64)()                    # rusage_info_v0: a uuid of 16 bytes, then its 10 numbers
    if ctypes.CDLL("/usr/lib/libproc.dylib", use_errno=True).proc_pid_rusage(pid, 0, ctypes.byref(usage)):
        raise OSError(ctypes.get_errno(), f"proc_pid_rusage of {pid}")
    return usage[2 + 7]                                 # ri_phys_footprint


# ── the app's side, a process of its own ─────────────────────────────────────
class App:
    """The app's client and what it heard since it was last asked; every method is one order over the pipe."""

    def __init__(self, link_handle: int):
        from edubotics_armlink import client  # noqa: PLC0415 - this process alone needs it

        self._lock = threading.Lock()
        self._last = self._state = self._teleop = None
        self._events = collections.deque(maxlen=8)
        self._stamps = {"follower": [], "leader": []}
        self.client = client.ArmLinkClient.from_handle(
            link_handle, on_follower=lambda sample: self._heard("follower", sample, sample.arrival_mono_ns),
            on_leader=lambda sample: self._heard("leader", sample, sample.request_mono_ns),
            on_link_state=lambda *state: setattr(self, "_state", state),
            on_teleop_state=lambda *state: setattr(self, "_teleop", state),
            on_event=lambda event: self._events.append(event.code))
        threading.Thread(target=self._beat, daemon=True).start()

    def _beat(self):
        while self.client.heartbeat():
            time.sleep(HEARTBEAT_S)

    def _heard(self, whose, sample, stamp_ns):
        with self._lock:
            self._stamps[whose].append(stamp_ns)
            if whose == "follower":
                self._last = sample

    def state(self):
        return self._state

    def story(self):
        """What the app knows when something went wrong."""
        return {"link": self._state, "teleop": self._teleop, "events": list(self._events)}

    def pose(self):
        with self._lock:
            return None if self._last is None else (list(self._last.q_rad), list(self._last.goal_rad))

    def stops(self):
        with self._lock:
            return None if self._last is None else self._last.stops

    def call(self, name, *args):
        answer = getattr(self.client, name)(*args)
        answer = getattr(answer, "result", answer)
        return answer.ok, f"{answer.code} {answer.detail} {answer.sentence_de}"

    def intervals(self):
        """How far apart the readings of the last round were, in ms: ``{whose: [p50, p99, longest, how many]}``."""
        with self._lock:
            stamps, self._stamps = self._stamps, {"follower": [], "leader": []}
        out = {}
        for whose, seen in stamps.items():
            apart = sorted((b - a) / 1e6 for a, b in zip(seen, seen[1:]))
            out[whose] = [round(x, 2) for x in (apart[len(apart) // 2], apart[int(0.99 * len(apart))], apart[-1])] + [
                len(seen)] if apart else None
        return out


def app(orders_handle: int, link_handle: int) -> int:
    from edubotics_armlink import ipc  # noqa: PLC0415

    orders, me = ipc.connection_from_handle(orders_handle), App(link_handle)
    while True:
        try:
            name, args = orders.recv()
        except (EOFError, OSError):
            return 0
        orders.send(getattr(me, name)(*args))


# ── the world and the rounds ─────────────────────────────────────────────────
class Wrong(Exception):
    """Something of a round did not happen; the run says so and goes on."""


class Classroom:
    def __init__(self, seed: int, plant=None):
        from edubotics_boardproto import convert  # noqa: PLC0415

        from . import armlink_child, feetech_sim, serial_line, softboard  # noqa: PLC0415

        self.convert, self.latches, self.random = convert, softboard.LATCH, random.Random(seed)
        ticks = [convert.rad_to_tick(q, sign) for q, sign in zip(POSE, convert.JOINT_SIGNS)]
        self.arm = feetech_sim.v1_arm(present=ticks, clock=armlink_child.PacedClock())
        self.board = softboard.SoftBoard(self.arm)
        self.port = armlink_child.WallPort(self.board, timeout=serial_line.IDLE_S)
        self.leader = feetech_sim.leader_arm(state="provisioned", present=ticks, clock=feetech_sim.RealClock())
        self.follower_line = serial_line.Line(self.port)
        self.leader_line = serial_line.Line(serial_line.FeetechBus(self.leader))
        ports = [self.follower_line.port, self.leader_line.port]
        self.leads_from = self.leader.servos[0].p
        code = serial_line.SETUP + ("" if plant is None else PLANT.format(what=PLANTS[plant])) + f"""
import logging
logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s %(threadName)s: %(message)s")     # to stderr: a round keeps it
from types import SimpleNamespace
from edubotics_armlink import __main__, discovery
vid, pid = discovery.ARMLINK_USB_IDS[0]
discovery.list_usb_ports = lambda: [SimpleNamespace(device=port, vid=vid, pid=pid) for port in {ports!r}]
__main__.entry()
"""
        apps_end, links_end = multiprocessing.Pipe()
        self.orders, orders_end = multiprocessing.Pipe()
        self.link = children.start_code(code, "--ipc-handle", links_end.fileno(), ends=[links_end])
        self.app = children.start_module("edubotics_devboard.long_run", "--app", orders_end.fileno(), apps_end.fileno(),
                                         ends=[orders_end, apps_end])
        for end in (apps_end, links_end, orders_end):
            end.close()
        self.must("connect", WITHIN_S)
        self.until(lambda: (self.ask("state") or ("",))[0] == "ok", "the arm is found")
        self.until(lambda: self.ask("state")[1] == "ok", "the leader is found")

    # ── asking and waiting ─────────────────────────────────────────────────
    def ask(self, name, *args):
        try:
            self.orders.send((name, args))
            if self.orders.poll(2 * WITHIN_S):
                return self.orders.recv()
        except (EOFError, OSError):
            pass
        raise Wrong(f"the app's side does not answer {name}; {self.app.said[-8:]} {self.link.said[-5:]}")

    def must(self, name, *args):
        """An order of the app's whose answer has to be ``ok``."""
        ok, said = self.ask("call", name, *args)
        if not ok:
            raise Wrong(f"{name}: {said}; {self.story()}")

    def until(self, there, what, within_s=WITHIN_S):
        end = time.monotonic() + within_s
        while not there():
            if time.monotonic() > end:
                raise Wrong(f"not within {within_s:.0f} s: {what}; {self.story()}")
            time.sleep(0.02)

    def pose(self):
        return self.ask("pose")

    # ── what a lesson does ─────────────────────────────────────────────────
    def ready(self):
        """The arm holds, nothing is latched and no leader leads, whatever the last round left. The app has read of the last stop,
        or the board does nothing for it (``stopped_since``)."""
        self.until(lambda: self.ask("stops") == self.board_view()["stops"], "the app has read of the board's last stop")
        if self.kernel()[0] == "teleop":
            self.must("teleop_off")
        latched = set(self.kernel()[1])
        if latched:
            self.must("clear_latch", latched)
        self.must("energise")

    def story(self):
        return f"the board is {self.kernel()}; the app: {self.ask('story')}; the arm link: {self.link.poll()} {self.link.said[-5:]}"

    def board_view(self):
        with self.port.lock:
            return self.board.view()

    def kernel(self):
        view = self.board_view()
        return view["state_name"], [name for name, bit in self.latches.items() if view["latch"] & bit]

    def goal(self):
        return list(self.board_view()["goal"])

    def moved_to(self, joint, goal):
        self.until(lambda: abs(self.pose()[0][joint] - goal) < 0.03, f"joint {joint + 1} at its goal", 15.0)

    def send(self, joint, by, seconds):
        start = self.pose()[1]
        goal = [q + (by if j == joint else 0.0) for j, q in enumerate(start)]
        self.must("traj", NAMES, [(0.0, start), (seconds, goal)])
        return goal[joint]

    def back(self, joint):
        """Home again, so that no walk leaves the arm's window however many rounds there are."""
        here = self.pose()[1][joint]
        self.moved_to(joint, self.send(joint, POSE[joint] - here, 1.0))

    def a_program(self):
        self.ready()
        joint = self.random.randrange(3)
        self.moved_to(joint, self.send(joint, self.random.choice((-0.3, 0.3)), 1.0))
        self.back(joint)

    def a_leader(self):
        self.ready()
        self.until(lambda: self.ask("state")[1] == "ok", "the leader is there")
        servo, sign = self.leader.servos[0], self.convert.JOINT_SIGNS[0]
        servo.p = self.leads_from           # a lead that was cut off left both where they were: 81 of 1 151 rounds paid for one
        if abs(self.pose()[0][0] - POSE[0]) > 0.03:
            self.back(0)
        self.must("teleop_prepare")
        self.must("teleop_on")
        for way in (0.02, -0.02):
            for _ in range(15):
                servo.p += way * sign / self.convert.spec.RAD_PER_TICK
                time.sleep(0.04)
            self.moved_to(0, self.convert.tick_to_rad(round(servo.p), sign))         # where the leader is
        self.must("teleop_off")

    def a_stop(self):
        self.ready()
        joint = self.random.randrange(3)
        self.send(joint, 0.5, 3.0)
        time.sleep(self.random.uniform(0.2, 1.5))
        self.must("stop", self.random.choice(("path", "hold")))
        time.sleep(1.0)                                             # a path is slowed down, not cut
        here = self.goal()
        time.sleep(0.5)
        if self.goal() != here:
            raise Wrong("the arm went on after a stop")
        self.ready()
        self.back(joint)

    def the_arms_cable(self):
        self.ready()
        joint = self.random.randrange(3)
        self.send(joint, 0.4, 2.0)
        time.sleep(self.random.uniform(0.1, 1.0))
        self.follower_line.pull()
        try:
            self.until(lambda: self.ask("state")[0] == "lost", "the app hears that the arm is gone", 5.0)
        finally:
            self.follower_line.plug()
        self.until(lambda: self.ask("state")[0] == "ok", "the arm is found again", 10.0)
        time.sleep(0.2)
        self.ready()
        self.back(joint)

    def the_leaders_cable(self):
        self.leader_line.pull()
        try:
            self.until(lambda: self.ask("state")[1] != "ok", "the app hears that the leader is gone", 5.0)
        finally:
            self.leader_line.plug()
        self.until(lambda: self.ask("state")[1] == "ok", "the leader is found again", 10.0)

    def a_pause(self):
        time.sleep(5.0)

    # ── one round and what it left ─────────────────────────────────────────
    def round(self) -> list:
        steps = [self.a_program, self.a_leader, self.a_stop, self.the_arms_cable, self.the_leaders_cable, self.a_pause]
        self.random.shuffle(steps)
        wrong = []
        for step in steps:
            try:
                step()
            except Wrong as said:
                wrong.append(f"{step.__name__}: {said}")
            if self.link.poll() is not None or self.app.poll() is not None:
                raise Wrong(f"a process is gone: arm link {self.link.poll()}, app {self.app.poll()}; {wrong} {self.link.said[-15:]}")
        return wrong

    def holds(self) -> dict:
        return {"arm link": holds(self.link.process.pid), "app": holds(self.app.process.pid)}

    def forget(self):
        """The world writes every packet down; a day of them is no property of the product."""
        with self.port.lock:
            for kept in (self.arm.packets, self.arm.write_log, self.board.frames, self.board.host_frames, self.board.flash_log):
                kept.clear()
        self.leader.packets.clear()

    def close(self):
        self.app.kill()
        self.link.kill()
        self.follower_line.close()
        self.leader_line.close()
        self.board.close()


def judged(lines) -> dict:
    """Every number of every process over the rounds: ``{"arm link memory_kb": [grows, by, tau, first, last]}``."""
    out = {}
    for name in ("arm link", "app"):
        for what, tolerance in TOLERANCE.items():
            values = [line["holds"][name][what] for line in lines]
            grows, by, tau = growth(values, tolerance)
            out[f"{name} {what}"] = [grows, round(by, 1), round(tau, 2), round(values[0], 1), round(values[-1], 1)]
    return out


def punctual(lines) -> dict:
    """The relay's and the board's readings at the beginning and at the end: medians of the first and the last ten rounds."""
    out, some = {}, max(1, min(10, len(lines) // 3))
    for whose in ("follower", "leader"):
        for part, rounds in (("first", lines[:some]), ("last", lines[-some:])):
            seen = [line["apart_ms"][whose] for line in rounds if line["apart_ms"][whose]]
            out[f"{whose} {part}"] = [round(statistics.median(one[k] for one in seen), 2) for k in (0, 1)] if seen else None
    return out


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--hours", type=float, default=8.0)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--log")
    parser.add_argument("--plant", choices=sorted(PLANTS))
    parser.add_argument("--app", nargs=2, type=int, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.app:
        return app(*args.app)
    lines, wrong, end = [], 0, time.monotonic() + args.hours * 3600
    log = open(args.log, "w", encoding="utf-8") if args.log else None
    room = Classroom(args.seed, args.plant)
    try:
        while time.monotonic() < end:
            begun, heard = time.monotonic(), len(room.link.said)
            said = room.round()
            wrong += len(said)
            line = {"round": len(lines), "took_s": round(time.monotonic() - begun, 1), "wrong": said, "holds": room.holds(),
                    "apart_ms": room.ask("intervals"), "arm_link": room.link.said[heard:][-40:]}
            room.forget()
            lines.append(line)
            for out in (log, sys.stdout):
                if out is not None:
                    print(json.dumps(line, ensure_ascii=False), file=out, flush=True)
    finally:
        room.close()
        verdict = {"rounds": len(lines), "wrong": wrong, "grows": [], "punctual_ms": None}
        if len(lines) > math.ceil(3 / (1 - WARM_UP)):
            numbers = judged(lines)
            verdict = {**verdict, "grows": [name for name, number in numbers.items() if number[0]], "numbers": numbers,
                       "punctual_ms": punctual(lines)}
        print(json.dumps(verdict, ensure_ascii=False, indent=1), flush=True)
        if log is not None:
            print(json.dumps(verdict, ensure_ascii=False), file=log, flush=True)
            log.close()
    return 1 if wrong or verdict["grows"] else 0


if __name__ == "__main__":
    sys.exit(main())
