# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The leader and the follower through the product's own arm link, with a bench program in the engine's place (spec B, B17: V1-LAG,
B13, X3, X12). It waits for the leader arm; until then it runs against the simulated pair (``edubotics_devboard.teleop_rig``).

``ArmLinkProcess`` starts ``edubotics_armlink`` as the station does: a process of its own on a pre-connected pipe, started by
the product's one start site (``edubotics_proc.spawn``). ``Pair`` is the engine: it speaks 20 heartbeats a second, asks the
operator, brings the follower to the leader (the sync glide: today's leg, judged by the driver's box model), switches
teleoperation on and keeps every sample both arms sent. It is one thread; ``wait`` is the only place where time passes.

The leader is a sensor. Nothing here writes to it: the arm link only reads it.
"""

from __future__ import annotations

import multiprocessing
import os
import sys
import threading

from . import announce, bench_arm, bench_bus, hat_arm, hat_link, keyboard, record, trips
from .hat_arm import BenchStop, WallClock, convert, spec

ENGINE = os.path.join(hat_link.NATIVE, "engine")
PATHS = [os.path.join(hat_link.NATIVE, "armlink"), os.path.join(hat_link.NATIVE, "protocol")]      # the arm link's own process
for _p in (ENGINE, PATHS[0]):
    if _p not in sys.path:
        sys.path.insert(0, _p)
HEARTBEAT_S = 0.05
CHILD = ("import sys; sys.path[:0] = {paths!r}; sys.argv = ['edubotics_armlink'] + sys.argv[1:]; "
         "from edubotics_armlink.__main__ import entry; entry()")
SYNC_GLIDE_S = 3.0
TELEOP_TRIES = 3


class ArmLinkProcess:
    """The arm link's process and this end of its pipe. ``follower``/``leader``: a port or „auto“."""

    def __init__(self, *, follower="auto", leader="auto", relay_tick="timer", log_dir=None):
        from edubotics_proc import spawn  # noqa: PLC0415 - only where a real pair is driven
        self.connection, theirs = multiprocessing.Pipe(duplex=True)
        argv = spawn.python_argv("-c", CHILD.format(paths=PATHS), "--ipc-handle", str(theirs.fileno()), "--follower", follower,
                                 "--leader", leader, "--relay-tick", relay_tick, "--bench",
                                 *(["--log-dir", log_dir] if log_dir else []))
        self.child = spawn.spawn_child(argv, inherit_handles=[theirs.fileno()])
        theirs.close()
        self.words = []
        for stream in (self.child.stdout, self.child.stderr):
            threading.Thread(target=lambda s=stream: self.words.extend(s.readlines()), daemon=True).start()

    def close(self):
        """The pipe's end ends the arm link; the board then holds by itself."""
        self.connection.close()
        try:
            self.child.wait(5.0)
        except Exception:  # noqa: BLE001 - it did not end by itself
            self.child.kill()
            self.child.wait()


def said_of_the_leader(result):
    """The arm link's own sentence when the LEADER is refused, in brackets: one code stands for a silent servo, a silent leader and a wrong torque limit,
    and only the sentence names the servo and what to do. Of the follower the bench says nothing it did not read (its sentences speak of the
    product's arm). This leader's supply has 6 V, and 12 V destroys its servos (``LEADER-DESIGN-O4.md``): no sentence sends him to another one."""
    return f" ({result.sentence_de.replace('12-V-Netzteil', '6-V-Netzteil')})" if result.code.startswith("leader_") and result.sentence_de else ""


GONE = {"absent", "lost"}                 # what the arm link says of a port (``link_states``: (when, the board's, the leader's, why))


class Pair:
    """The engine's seat. ``make(**callbacks)`` gives an ``ArmLinkClient`` with these callbacks; ``wait(seconds)`` lets time pass and
    keeps the heartbeats going (default: this computer's clock)."""

    def __init__(self, make, *, wait=None, clock=WallClock, say=print):
        self.followers, self.leaders, self.healths, self.events = [], [], [], []
        self.link_states, self.teleop_states = [], []
        self._typed_at = 0                      # how many ``link_states`` there were at the last typed word
        self.clock, self.say = clock, say
        self.client = make(on_follower=self.followers.append, on_leader=self.leaders.append, on_health=self.healths.append,
                           on_event=self._event, on_link_state=lambda *a: self.link_states.append((clock.now(), *a)),
                           on_teleop_state=lambda *a: self.teleop_states.append((clock.now(), *a)))
        self.wait = wait or self._wait
        self.geometry = bench_arm.driver_ast.load_geometry()
        self._next_beat = 0.0
        self.image = {}                   # what the board says it runs, for the record's parameters
        self.trips, self.trip_facts = [], None       # as ``hat_arm.HatArm`` has them

    def _event(self, event):
        self.events.append(event)
        if event.code == "collision":
            self.trips.append(trips.Trip({"data": event.data, "joint_mask": event.joint_mask}, self.trip_facts))

    def _wait(self, seconds, until=None):
        end = self.clock.now() + seconds
        while self.clock.now() < end:
            if until is not None and until():
                return True
            if self.clock.now() >= self._next_beat:
                self.client.heartbeat()
                self._next_beat = self.clock.now() + HEARTBEAT_S
            self.clock.sleep(0.005)
        return until is not None and until()

    def now_ns(self):
        """The clock the samples are stamped with (``time.monotonic_ns``, the arm link's)."""
        return self.client._clock.monotonic_ns()                  # noqa: SLF001 - the one clock both sides read

    def must(self, what, result):
        if not result.ok:
            raise BenchStop(f"{what}: {result.code}" + said_of_the_leader(result))
        return result

    def connect(self):
        self.must("the arm link", self.client.connect())
        self.wait(1.0)
        info = self.client.firmware_info()
        if info.result.ok:                # as every record of a program that moves the arm says it (``hat_link.image_words``)
            self.image = {"image": info.fw_version, "git_sha": bytes(info.git_sha).hex()}
        self._typed_at = len(self.link_states)
        if not self.followers:
            raise BenchStop("no follower: is the HAT's ESP32 socket plugged in, SW1 in the ESP32 position, the 12 V on? "
                            + (f"The arm link says {self.link_states[-1][1:]}" if self.link_states else ""))
        seen = self.seen()
        if seen is not None and seen.on:
            bench_bus.POWER.stands()
            self.say(bench_bus.ALREADY.format(bench_bus.named(seen.on)))

    def typed(self, ask, question):
        """The word before a motion. It alone lets the arm move again once a port had gone; one typed while the board's cable is still out does not."""
        keyboard.go(ask, question)
        self._typed_at = len(self.link_states) - bool(self.link_states and self.link_states[-1][1] in GONE)

    def went_away(self, since=None):
        """The link states since ``since`` (None: the last typed word) in which one of the two ports was gone. The arm link takes a port that comes
        back by itself, and somebody had his hand at its cable."""
        return [state for state in self.link_states[self._typed_at if since is None else since:] if GONE & set(state[1:3])]

    def _may_move(self):
        if self.went_away():
            raise BenchStop(hat_arm.UNTYPED)

    def energise(self):
        self._may_move()
        latches = hat_arm.latches(self.followers[-1].latch_mask)
        if latches:
            self.must("the latches", self.client.clear_latch(latches))
        bench_bus.POWER.asked()
        self.must("ENERGISE", self.client.energise())
        self.wait(0.3)

    def glide(self, target, seconds=SYNC_GLIDE_S, purpose="program"):
        """The product's leg to ``target`` (radians, six joints) from the goal the follower holds."""
        self._may_move()
        begin = list(self.followers[-1].goal_rad)
        points = bench_arm.quintic_leg(begin, list(target), seconds)
        at = begin
        for q, _t in points:
            low = self.geometry.swept_lowest_z(at[:5], q[:5], self.geometry.V1)
            if low is None or low < 0.0:
                raise BenchStop("the way there would bring the arm below the table")
            at = q
        self.must("the glide", self.client.traj(list(spec.JOINT_NAMES), [(t, q) for q, t in points], purpose=purpose))
        self.wait(points[-1][1] + 0.4)

    def mode(self, name):
        """``client.mode``; „hold" stops the arm and goes out at any time."""
        if name != "hold":
            self._may_move()
        self.must("the mode", self.client.mode(name))

    def setpoint(self, q, slope, dt):
        """One row of a stream (``client.setpoint``)."""
        self._may_move()
        self.client.setpoint(q, slope, dt)

    def teleop(self):
        """The follower brought to the leader, then teleoperation on. A leader that still moves is asked for again."""
        self._may_move()
        for _ in range(TELEOP_TRIES):
            prepared = self.client.teleop_prepare()
            self.must("the leader", prepared.result)
            self.glide(prepared.leader_action_q, purpose="sync_glide")
            self.must("the leader", self.client.teleop_prepare().result)
            self._may_move()                  # the glide took its seconds
            on = self.client.teleop_on()
            if on.ok:
                self.wait(0.2)
                return
            if on.code != "teleop_not_synced":
                break
            self.say("The leader moved meanwhile: hold it still")
        raise BenchStop(f"teleoperation does not begin: {on.code}")

    def still_on(self):
        """Why teleoperation ended, or None."""
        state = self.teleop_states[-1] if self.teleop_states else None
        return None if state is None or state[1] in ("on", "prepared") else f"teleoperation ended: {state[1]} ({state[2]})"

    def forget(self):
        for kept in (self.followers, self.leaders, self.healths):
            del kept[:-1]

    def end(self, ask):
        """Teleoperation off, the arm limp after the operator's word."""
        self.teleop_off()
        keyboard.go(ask, LIMP)
        self.wait(0.05)
        for _attempt in range(hat_arm.TORQUE_OFF_ATTEMPTS):
            seen = self.seen() if self.client.torque_off().ok else None
            if seen is not None and not seen.on:
                if seen.limp:
                    bench_bus.POWER.off()
                return
        bench_bus.POWER.holds(bench_arm.TORQUE_OFF_FAILED, self.say)

    def teleop_off(self):
        """The follower follows no more: the arm link says so, or the program ends here."""
        self.must("teleoperation off", self.client.teleop_off())
        self.wait(0.3)

    def seen(self):
        """``bench_bus.Seen``: what the follower's servos say of their torque now (``hat_link.torque_said``); None when nobody tells."""
        heard = len(self.followers)
        if not self.wait(hat_link.LOOK_S, until=lambda: len(self.followers) > heard):
            return None
        since_us, mark, found = self.followers[-1].board_us, len(self.healths), []

        def told():
            found[:] = [hat_link.torque_said(health.board_us, health.servos, since_us) for health in self.healths[mark:]]
            return found and not found[-1].silent
        self.wait(hat_link.LOOK_S, until=told)
        return found[-1] if found else None

    def close(self):
        """Every way out: the arm link hears no more; the board holds, and lets go after five minutes without a word. An ENERGISE that was on its way
        when the program was stopped is waited for. Then the servos are looked at (``bench_bus.Power.look``)."""
        if bench_bus.POWER.on and self.followers and not self.followers[-1].torque_mask:
            self.wait(hat_arm.ENERGISED_WITHIN_S, until=lambda: self.followers[-1].torque_mask)
        seen = self.seen()
        if seen is None and self.followers and self.followers[-1].torque_mask:
            bench_bus.POWER.holds(hat_arm.UNHEARD, self.say)
        else:
            bench_bus.POWER.look(seen, hat_arm.HOLDS_ALONE, self.say)
        self.client.close()
        for trip in self.trips:
            trip.was(None)

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        self.close()


# ── the two arms on one clock (pure) ────────────────────────────────────────
def board_offset_ns(followers):
    """This computer's clock less the board's (ns), from the STATE that travelled fastest."""
    return min(f.arrival_mono_ns - f.board_us * 1000 for f in followers)


def whole(leaders):
    """The readings in which all six servos answered: a missing one stands as tick 0, which is no position."""
    return [s for s in leaders if s.ok_mask == (1 << len(spec.LEADER_SERVO_IDS)) - 1]


def fold(leaders, followers):
    """What ``teleop_lag.analyse`` takes: ``({joint: (times s, rad)}, {the same of the follower})``. A leader reading is stamped at the
    middle of its request, a follower's at the board's own time on this computer's clock."""
    seen = whole(leaders)
    offset = board_offset_ns(followers)
    t_leader = [(s.request_mono_ns + s.arrival_mono_ns) / 2e9 for s in seen]
    t_follower = [(f.board_us * 1000 + offset) / 1e9 for f in followers]
    return ({name: (t_leader, [s.action_rad[j] for s in seen]) for j, name in enumerate(spec.JOINT_NAMES)},
            {name: (t_follower, [f.q_rad[j] for f in followers]) for j, name in enumerate(spec.JOINT_NAMES)})


def goal_of(sample):
    """The ticks the relay sends for a leader's reading."""
    return tuple(convert.command_ticks(sample.action_rad))


def add_arguments(parser):
    parser.add_argument("--port", default="auto", help="the HAT's ESP32 port (default: found by itself)")
    parser.add_argument("--leader-port", default="auto", help="the leader's own adapter (default: found by itself)")
    parser.add_argument("--bench", action="store_true", help="I am at the bench, a hand near the 12 V switch (required)")
    hat_link.add_rig_arguments(parser)


UNDER_POWER = hat_arm.UNDER_POWER
FOLLOW = ("THE ARM MOVES. It comes to where the leader stands, in about 3 s, and follows it from then on. Hold the leader STILL and move it only when "
          "you read GO. Nobody within the 70 cm of the arm. Type follow and Enter, then minimise this window ")
LIMP = announce.limp(announce.BOARD, "wherever the leader brought it")
GO = "\aGO: "


def announcement(what):
    """Of a program with the pair: the follower comes under power where it lies and moves only after ``FOLLOW``."""
    return announce.Announcement(what, announce.ANYWHERE, announce.BOARD, "pair", first="First it comes under power where it lies and holds there.")


def session(args, run, *, gate, relay_tick="timer", say=print, make=None, wait=None, clock=WallClock):
    """``run(pair)`` on the real pair, or on what ``make`` gives (a simulated one)."""
    process = None
    if make is None:
        process = ArmLinkProcess(follower=args.port, leader=args.leader_port, relay_tick=relay_tick)
        from edubotics_armlink.client import ArmLinkClient  # noqa: PLC0415

        def make(**callbacks):
            return ArmLinkClient.from_connection(process.connection, **callbacks)
    try:
        with Pair(make, wait=wait, clock=clock, say=say) as pair:
            pair.connect()
            pair.trip_facts = trips.facts(args, gate, rig=record.rig(args, board="hat_a"), image=pair.image, say=say)
            return run(pair)
    finally:
        if process is not None:
            process.close()
            for line in process.words[-20:]:
                say("  arm link: " + line.decode("utf-8", "replace").rstrip())
