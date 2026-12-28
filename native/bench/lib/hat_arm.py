# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The V1 behind the HAT, for the bench programs that move it (spec B, B09: B4, B5, B10, HIL).

``HatArm`` is one host on one thread: ``run`` reads what the board sends and writes a HEARTBEAT every 50 ms, a
stream's rows on time, and nothing else. A host that stalls or dies is therefore simply one that does not call
``run`` — which is what the programs measure.

The arm moves only as the product moves it: ``energise`` is the board's ENERGISE with its guards, ``glide_home`` the
driver's own HOME glide (its floor check, its points), ``play`` a path whose waypoints are judged first by the
driver's box model and converted by the arm link's own ``convert.traj_frames``. The camera tower is not judged: the
programs ask for it to be taken off.

How long after a word the board acted is read from the board's clock alone (``silence``, ``shown``): a command that changes
nothing goes out ahead of the word in the same write, and the STATE that names it is the cycle that took both. When a command had arrived the board
says itself, too: a DIAG_ECHO behind it in the same write is answered by the link's own task, whatever the cycle does (``arrived``). A time by this
computer's clock can prove that something was quick, never that it was slow: whatever holds this computer up adds to it.

**A case in which the board heard nothing for too long tells nothing, whatever came out of it, good or bad**: it has no verdict and is run again, three times at
most (``run_cases``). Every heartbeat carries a mark, so the board's own time says how long that was, and this computer's whether it had spoken (``held_up``). What no silence brings about
counts all the same (``Certain``). So a sound board does not fail by this computer, and a wrong one does not pass by it.

Only where the moment of a stream's row matters is the board's clock laid beside this computer's (``board_time``), from
the STATE and the PROBE round trip that travelled fastest; ``jitter_us`` is how much slower nine in ten were, and a judgement finer
than that is not made. A board whose clock runs at another rate than this computer's is refused (``CLOCK_PPM``): its „one second“
would be its own.

Every position is counted from its goal the short way round as it comes in (``hat_bars.near``), and after every case the
arm must stand where the program sent it (``run_cases``), whatever the case itself looked at.

An arm left without a word is held by the board (link loss: it stops and holds), and falls limp when no host has
spoken for 300 s. So a program that fails leaves it standing and says so; only ``release``, after the operator typed its word,
switches the torque off. A program that asks the operator something is silent too, for as long as he takes:
``asks`` tells him so with every question while the arm is under power (and speaks to the board once more right before, so
that the minutes it promises begin with the question), and ends the case when he took longer than the board waits. All of
this rests on the board reaching the servos: whoever moves SW1 away lets the arm go limp first.

Nothing moves unannounced: ``stand`` asks with the program's own announcement (``lib/announce.py``) before the torque comes on, and
``cases_run`` says before every case what moves in it. It is also how a program runs its cases: the record is saved after each
one, and Ctrl+C, a closed console or a defect in the program end the run with the record of what was finished; only then does
the exception go on.
"""

from __future__ import annotations

import contextlib
import json
import math
import random
import re
import time

from . import announce, before, bench_arm, bench_bus, driver_ast, hat_bars, hat_link, keyboard, records, trial, trips
from . import record

from edubotics_armlink import transport  # noqa: E402 - hat_link put both on the path
from edubotics_boardproto import NAMES_STOPS  # noqa: E402
from edubotics_boardproto import _generated as G  # noqa: E402
from edubotics_boardproto import arm_spec_gen as spec  # noqa: E402
from edubotics_boardproto import convert  # noqa: E402
from edubotics_boardproto.reference import collision  # noqa: E402

HEARTBEAT_S = 0.05              # the arm link's period (main spec §8.3)
READ_TIMEOUT_S = 0.005          # a STATE comes every 10 ms
CONNECT_S = 5.0                 # a port that comes back after the cable was plugged in, and a board that boots
PORT_S = 15.0                   # a port whose cable is said to be in again: Windows has it within 2 s
AT_THE_HAT = (f"The port is not there. So it is the cable, not the board: into the HAT's {before.ESP32_SOCKET}, and into the same USB socket of the "
              "computer as before.")
AT_THE_COMPUTER = ("The port is not there. So it is the cable: into the same USB socket of this computer as before. Do not go to the arm, it was UNDER POWER "
                   "when the board was last heard.")
STILL_NOT_THERE = "The session ends here: the port is not there. Not with another cable either? Call the build session."
# Somebody had his hand at the cable, and where it ends is at the foot of the arm: nothing moves again before he has typed a word (``HatArm.typed``).
AFTER_THE_CABLE = announce.again("The cable was out. It glides back to HOME in 3 s.", "home")
UNTYPED = "the port had gone, and nobody has typed a word since: nothing moves"
TICK_US = 10_000
N = len(spec.SERVO_IDS)
IDS = spec.SERVO_IDS
ALL_SERVOS = (1 << N) - 1
RING_ITEMS = 1000               # the board's last 10 s
CLOCK_PPM = 2_000               # 2 ms in the longest second a program judges; the board's crystal is good for 50
MAX_JITTER_US = 5_000           # a link less steady than this cannot say in which cycle a row arrived
LOST_MOST = 3
SEEN_S = 0.1                    # until a STATE shows that a command was taken; a computer that hangs takes longer, and asks again
SEEN_TRIES = 8
SILENT_S = spec.T_LINK_US / 1e6  # without a word for so long the board stops by itself, as it must
NEAR_S = 0.1                    # the way of a word, and the time between two
ROWS_TOUCHED_S, ROWS_LATE_S = 0.15, 0.075       # between two heartbeats at the board, 0.05 and a cycle or two on a quiet computer
TRIES = 3                       # of a case that this computer held up
LATE_S = 0.05                   # from a command's arrival until the board takes it: it looks once in 10 ms
NOT_TAKEN = 3                   # so many words the board had and did not take in time are no garbled frame
CLOCK_SPAN_S = 5.0              # between two comparisons, so that the link's jitter does not look like a rate
STATE_NAME = {getattr(G, k): k[len("KERNEL_STATE_"):].lower() for k in dir(G) if k.startswith("KERNEL_STATE_")}
ASKS_NO_SERVO = ("bus_silent", "passthrough")
IN_MOTION = ("moving", "stopping", "teleop", "setpoint")        # where a silence counts; in a hold and a limp arm it changes nothing
LATCH = {k[len("LATCH_BIT_"):].lower(): 1 << getattr(G, k) for k in dir(G) if k.startswith("LATCH_BIT_")}
HOME = tuple(spec.HOME_JOINTS_RAD) + (spec.GRIPPER_OPEN_RAD,)
HOLD_S = spec.T_IDLE_TORQUE_OFF_US / 1e6
LOST = LATCH["link_lost"] | LATCH["setpoint_lost"] | LATCH["teleop_lost"]       # what it latches then
UNDER_POWER = f"(The arm is under power. Without an answer it falls limp by itself in {HOLD_S / 60:.0f} minutes.)\n"
UNDER_POWER_UNHEARD = f"(Nothing is heard from the board. The arm was under power when it last spoke, and falls limp by itself within {HOLD_S / 60:.0f} minutes.)\n"
TORQUE_OFF_ATTEMPTS = 2
ENERGISED_WITHIN_S = 0.5            # the board says that the six servos are on, or has refused, long before that (13 ms on the simulated bus)
UNHEARD = ("NOTHING IS HEARD FROM THE BOARD ANY MORE, and the arm was UNDER POWER when it last spoke. Without a word from this computer it holds for 300 s and then "
           "falls limp. Put a hand under the forearm and switch the arm's 12 V supply off.")
HOLDS_ALONE = ("THE ARM IS STILL ENERGISED: it holds where it stands and falls limp 300 s after this program's last "
               "word. Put a hand under the forearm and switch the arm's 12 V supply off.")


class BenchStop(RuntimeError):
    """The session cannot go on; the sentence says why."""


class NotDone(BenchStop):
    """What was to be measured did not happen (a cable not pulled in time): no fault of the board, no verdict."""


class PortGone(BenchStop):
    """The port does not open. It belongs to the USB chip, which answers without any firmware: that is the cable, never the board's failure."""


class Uneven(NotDone):
    """This computer, or its line, held the case up, or was too uneven for what was to be judged: no word about the arm or the board."""


class Certain(str):
    """A failure that no silence brings about: what the board's own clock proves (a word that had arrived, and when it was obeyed), a servo that let go, a restart, what he
    himself has seen. It counts at once, whatever this computer did (``run_cases``). A board that takes a command late holds up the marks behind it, too, and so looks like a
    line that was held up: the later it is, the more it needs this."""


QUIETER = ("What helps, in this order: close every other program and plug in the computer's mains cable; another USB socket, without a hub, and another USB cable; another computer. "
           "If it is the same there, suspect the board: call the build session.")


class NotInFirmware(NotDone):
    """The board says that it does not have what the case needs: with this firmware nothing is left to do about it."""


class WallClock:
    """This computer's fine clock (``time.monotonic`` steps every 15.6 ms on Windows before Python 3.13)."""

    now = staticmethod(time.perf_counter)
    sleep = staticmethod(time.sleep)


def code_name(code):
    return "ok" if code == 0 else hat_link.CODE_NAMES.get(code, code)


def around_goals(fields):
    """A STATE or a ring item with its positions counted from their goals."""
    return dict(fields, pos=[hat_bars.near(p, g) for p, g in zip(fields["pos"], fields["goal"])])


class Unheard(dict):
    """A STATE in whose cycle the board did not hear every servo. It goes on telling where such a one stood last, and only ``missed_mask`` says so: that is no
    reading, and whoever asks for the positions here is told which servo it is. ``old_pos``: what the board told, for who wants the last place."""

    def __init__(self, fields):
        super().__init__({k: v for k, v in fields.items() if k != "pos"}, old_pos=fields["pos"])

    def __missing__(self, key):
        if key != "pos":
            raise KeyError(key)
        silent = ", ".join(str(sid) for j, sid in enumerate(IDS) if self["missed_mask"] >> j & 1)
        raise BenchStop(f"the board does not hear servo {silent}: where the arm stands nobody knows. Look at the servo cables and at the 12 V")


def rad_of(ticks):
    return [convert.tick_to_rad(t, spec.JOINT_SIGNS[j]) for j, t in enumerate(ticks)]


def newest_motion(items):
    """The snapshots from the begin of the newest motion (a path or a mode, out of a hold) on; [] without one."""
    going = [STATE_NAME.get(f["kernel_state"]) in ("moving", "teleop", "setpoint") for f in items]
    begin = max((i for i in range(1, len(items)) if going[i]
                 and STATE_NAME.get(items[i - 1]["kernel_state"]) == "hold"), default=None)
    return [] if begin is None else items[begin:]


def latches(mask):
    return sorted(name for name, bit in LATCH.items() if mask & bit)


def trip_said(event):
    """What the collision stop's EVENT says, in his words."""
    residuals, overload = collision.event_residuals(event["data"])
    joints = [j + 1 for j in range(len(residuals)) if event["joint_mask"] >> j & 1]
    return "the board's collision stop tripped: " + ", ".join(
        f"joint {j} ({'the servo reports an overload' if overload >> (j - 1) & 1 else f'{residuals[j - 1]:+d} beside the load it expects'})" for j in joints)


class HatArm:
    def __init__(self, opener, *, clock=WallClock, say=print, period_s=HEARTBEAT_S):
        """``opener()`` opens the board's port (``hat_link.open_port``)."""
        self.opener = opener
        self.clock = clock
        self.say = say
        self.period_s = period_s
        self.link = self.ser = None
        self.hello = None
        self.heard = []                 # (arrival s, name, fields) of everything but PROBE_ACK and HELLO_ACK
        self._state = None              # the newest STATE; the bench image sends its currents behind it
        self.trips = []                 # the collision stop's trips (``trips.Trip``) nobody has accounted for yet
        self.trip_facts = self.case = None      # what the list of trips says beside each
        self.last_heartbeat = None      # when the last one was written
        self.beating = False
        self.certain = []               # what a case has found so far that no silence brings about (``sure``)
        self.beats = []                 # [(the number of a heartbeat's mark, how long the program had meant to be silent before it, whether rows ran, when it was written)]
        self._away_s = math.inf         # how long it has meant to since the last one
        self._rowed = False             # whether a row was due since then
        self.rows = []                  # the stream: [(due s, SETPOINT fields)], sent by ``run`` when due
        self.sent = []                  # [(when it was written, its fields)] of the stream's rows so far
        self._compared = None           # (boot_id, host s, offset, trip) of the first clock comparison of this boot
        self.clock_proven = False       # the board's second has been held against this computer's (``compare_clocks``)
        self._next_beat = 0.0
        self.last_command = self.last_mark = self.last_echo = self.last_asked = 0
        self._offset_us = self._trip_us = None
        self.measured_jitter_us = None
        self.uneven = "the clocks were not compared"     # why nobody may judge by ``jitter_us``; None: he may
        self.torque_mask = 0            # the last the board said
        self.asked = False              # for torque, and the board has not said 0 since it answered
        self.ended = None               # the Ctrl+C or the defect that ended the run, raised again after its record
        self.port_was_gone = False      # since the last typed word: then nothing that moves the arm goes out
        self._driver = None
        self.geometry = driver_ast.load_geometry()
        self.bars = hat_bars.BEFORE_X2   # what this arm may hang and trail by (``cases_run`` asks the records)
        self.payload_g = 0.0             # what the program has had him put into the claw

    @property
    def driver(self):
        """The driver's constants and pure functions (its HOME glide, its floor and edge rules)."""
        if self._driver is None:
            self._driver = driver_ast.load_driver(driver_ast.load_bus())
        return self._driver

    # ── the session ────────────────────────────────────────────────────────
    def connect(self, within_s=None, beating=True, port_within_s=None):
        """The port opened, PROBE answered, HELLO accepted, heartbeats begun (or, on purpose, not). Returns the HELLO_ACK. ``PortGone``, and no link, when it
        is the port that is missing, already after ``port_within_s`` if it never opened; every other ``BenchStop`` is a board that says nothing, or a port
        that opens and then fails."""
        now = self.clock.now()
        end = now + (CONNECT_S if within_s is None else within_s)
        port_end = end if port_within_s is None else min(end, now + port_within_s)
        while True:
            why, gone = "no PROBE_ACK: is the board powered, SW1 in the ESP32 position and the right port named?", False
            try:
                self.disconnect()
                self.ser = self.opener()
                port_end = end
                self.ser.timeout = READ_TIMEOUT_S
                self.link = hat_link.HatLink(self.ser, clock=self.clock.now)
                if self.link.probe(attempts=5, spread=0.5) is not None:
                    self.hello = self.link.hello()
                    self.torque_mask = self.hello["torque_mask"]
                    break
            except OSError as exc:  # the cable is not back yet; or another program still has the port: nobody's hand was at it then
                gone = self.ser is None
                why = f"the port {'does not open' if gone else 'opens, and then it fails'}: {exc}"
                self.disconnect()
                self.port_was_gone |= not isinstance(exc, transport.PortBusy)
            if self.clock.now() > (port_end if gone else end):
                raise (PortGone if gone else BenchStop)(why)
            self.clock.sleep(0.1)
        self.beating = beating
        if beating:
            self._beat()
        return self.hello

    def plugged_in_again(self, *asks, within_s=None):
        """``connect`` behind a hand at the USB cable. Each of ``asks`` has him plug it in; the next one only when the port was not there."""
        for asked, ask in enumerate(asks, 1):
            ask()
            try:
                return self.connect(within_s, port_within_s=PORT_S)
            except PortGone:
                if asked == len(asks):
                    raise
                self.say(AT_THE_COMPUTER if self.torque_mask else AT_THE_HAT)

    def disconnect(self):
        """The port closed, without a word to the board."""
        self.beating, self._away_s = False, math.inf
        self.rows = []
        ser, self.ser, self.link = self.ser, None, None
        if ser is not None:
            try:
                ser.close()
            except OSError:
                pass

    def _at_the_port(self, call, *args):
        """``call`` reads or writes the port. One that fails is remembered until the next typed word, and the stream goes no further."""
        try:
            return call(*args)
        except OSError:
            self.port_was_gone, self.rows = True, []
            raise

    def typed(self, ask, question):
        """The word before a motion. It alone lets the arm move again once the port had gone."""
        keyboard.go(ask, question)
        self.port_was_gone = False

    def after_the_cable(self, ask):
        """Before the way home, when somebody was at the cable of an arm under power. The port must be there before he is asked."""
        if self.port_was_gone and self.torque_mask and self.state()["torque_mask"]:
            self.typed(ask, AFTER_THE_CABLE)
            self.clear_latches()              # a second without a word is over while he read

    def _beat(self):
        """With its mark only while the arm has torque: nobody judges a limp one's silences (``held_up``), and with a command under way the board refuses
        what an update asks for (``busy``)."""
        self.last_heartbeat = self.clock.now()
        marks = [self._beats_marker()] if self.torque_mask else []
        if not marks:
            self._away_s = math.inf           # and the time until the next mark is nobody's silence
        self._at_the_port(self.link.send_together, *marks, ("HEARTBEAT", {"session_nonce": self.link.nonce}))
        self._next_beat = self.last_heartbeat + self.period_s

    def sure(self, text):
        """A ``Certain`` failure that counts also when the case breaks off behind it."""
        self.certain.append(Certain(text))
        return self.certain[-1]

    # ── when the board took a word, by its own clock ───────────────────────
    def _marker(self):
        """A command that changes nothing. STATE names the last one the board took."""
        self.last_command = self.last_mark = self.last_command + 1
        return "CLEAR_LATCH", {"cmd_id": self.last_command, "mask": 0}

    def _beats_marker(self):
        """The mark ahead of a heartbeat."""
        marker = self._marker()
        self.beats.append((self.last_mark, self._away_s, bool(self.rows) or self._rowed, self.clock.now()))
        self._away_s, self._rowed = 0.0, False
        return marker

    def taken(self, cmd_id, since=0):
        """The board's time of the cycle that took this command; None as long as no STATE shows it or a later one, or when the STATE before that one is
        missing (then it may have been the cycle before)."""
        states = self.named("STATE", max(0, since - 50))
        return next((f["board_us"] for before, f in zip(states, states[1:]) if f["last_cmd_id"] >= cmd_id > before["last_cmd_id"]
                     and f["board_us"] - before["board_us"] < 1.5 * TICK_US), None)

    def held_up(self, since=0, found=()):
        """Why a case since ``heard[since]`` tells nothing, by the board's clock: in a motion it heard no heartbeat for so long, longer than the program had meant to be silent.
        Whether this computer had written none, or a board that reads its line late looks so. None: nothing touched it. Without a word for a second the arm stops, whatever the case is. Where rows ran a tenth of a second sends the goal off its way. Two late cycles
        never make a wrong board pass, but a right one miss the bars that say where the goal was: they count when nothing else was ``found`` wrong (``hat_bars.OfARow``)."""
        rows_most_s = ROWS_LATE_S if found and all(isinstance(f, hat_bars.OfARow) for f in found) else ROWS_TOUCHED_S
        longest, whose, heard_us, clock_us, k, moved = 0.0, "", None, 0, 0, False
        for f in self.named("STATE", max(0, since - 50)):
            if f["board_us"] < clock_us:                        # it has restarted
                heard_us = None
            clock_us, first, moves = f["board_us"], k, STATE_NAME.get(f["kernel_state"]) in IN_MOTION
            moved = moved or moves
            while k < len(self.beats) and self.beats[k][0] <= f["last_cmd_id"]:
                k += 1
            if k == first:
                continue
            silent_s = math.inf if heard_us is None else (clock_us - heard_us) / 1e6
            meant_s, rows = sum(beat[1] for beat in self.beats[first:k]), any(beat[2] for beat in self.beats[first:k])
            own_s = silent_s - meant_s
            if heard_us is not None and moved and silent_s > longest and (silent_s >= SILENT_S - NEAR_S and own_s >= NEAR_S or rows and own_s >= rows_most_s):
                written = [beat[3] for beat in self.beats[max(0, first - 1):k]]
                here_s = max((b - a for a, b in zip(written, written[1:])), default=0.0)
                longest, whose = silent_s, "and this computer said nothing" if silent_s - here_s <= 2.5 * TICK_US / 1e6 else "though this computer spoke: its line, or the board itself"
            heard_us, moved = clock_us, moves
        return f"the board heard nothing for {longest:.2f} s, {whose}" if longest else None

    def _echo(self):
        """A question that every image answers at once, by its number: „not in this image" is an answer, too."""
        self.last_command = self.last_echo = self.last_command + 1
        return "DIAG_ECHO", {"cmd_id": self.last_echo, "data": b"?"}

    def arrived(self, since):
        """(the board's time when it answered the last ``_echo``: the latest it can have been, to the cycle; when that answer came). None without one. The
        link's own task answers, whatever the cycle does, so a word in the same write had arrived by then."""
        k = next((k for k in range(since, len(self.heard)) if self.heard[k][1] == "ACK" and self.heard[k][2]["cmd_id"] == self.last_echo), None)
        after = None if k is None else next((f for _at, n, f in self.heard[k:] if n == "STATE"), None)
        return None if after is None else (after["board_us"], self.heard[k][0])

    def shown(self, word=None, beat=False):
        """Sends a mark, ahead of ``word()``'s frame (``beat``: a heartbeat) in the same write, until a STATE shows it within ``SEEN_S``: the board's time of the cycle
        that took it. The word arrives with it or just behind it. Rows that run go on, and one follows the word. A board that has it and goes on
        for ``LATE_S`` without taking it is slow, whatever this computer does."""
        not_taken = 0
        for _ in range(SEEN_TRIES):
            if beat:
                marker, said = self._beats_marker(), [word()]
            else:                         # a row waits for its moment, and the heartbeats go on meanwhile: the numbers go out in their order
                said, marker = [word()] if word else [], self._marker()
            messages, since = [marker, *said, self._echo()], self.mark()
            cmd_id, sent = self.last_mark, self._at_the_port(self.link.send_together, *messages)
            if self.run(SEEN_S, until=lambda: self.taken(cmd_id, since) is not None and (not self.rows or self.sent[-1:] and self.sent[-1][0] > sent)):
                return self.taken(cmd_id, since)
            came, last = self.arrived(since), self.named("STATE")[-1:]
            not_taken += bool(came and last[0]["last_cmd_id"] < cmd_id and last[0]["board_us"] - came[0] > LATE_S * 1e6)
            if not_taken == NOT_TAKEN:
                raise BenchStop(self.sure(f"{NOT_TAKEN} times the board had a word of this computer and did not take it within {LATE_S * 1000:.0f} ms"))
        raise Uneven(f"{SEEN_TRIES} times the board did not show within {SEEN_S * 1000:.0f} ms that it had taken a word of this computer")

    def last_heartbeat_taken(self):
        """The heartbeats end: the board's time of the cycle that took the last one."""
        self.beating = False

        def word():
            self.at_any_moment()
            self.last_heartbeat, self._away_s = self.clock.now(), math.inf
            return "HEARTBEAT", {"session_nonce": self.link.nonce}
        try:
            return self.shown(word, beat=True)
        except BenchStop:
            self.beating = True
            raise

    def last_row_taken(self):
        """The stream's rows end, and the heartbeats go on: the same of the last row."""
        rows, self.rows = self.rows, []

        def word():
            self.run(max(0.0, rows[0][0] - self.clock.now()))
            self.at_any_moment()
            while len(rows) > 1 and rows[1][0] <= self.clock.now():
                rows.pop(0)
            _due, fields = rows.pop(0)
            self.sent.append((self.clock.now(), fields))
            return "SETPOINT", fields
        return self.shown(word)

    def at_any_moment(self):
        """The loop wakes when the board has spoken, so without this a last word would always come at the same moment of the board's cycle, and a stop that
        is late by half a cycle would show every time or never."""
        self.clock.sleep(random.uniform(0.0, TICK_US / 1e6))

    def silence(self, seconds):
        """The host says its last heartbeat and is gone for ``seconds`` from the moment it knows that it arrived; then its heartbeats go on. The
        board's time of the cycle that took the last one."""
        taken = self.last_heartbeat_taken()
        self.rows = []
        self.stall(seconds)
        self.beating = True
        return taken

    def run(self, seconds, until=None):
        """The host's loop for ``seconds``, or until ``until()`` holds (then True)."""
        end = self.clock.now() + seconds
        while True:
            now = self.clock.now()
            while self.rows and self.rows[0][0] <= now:
                _due, fields = self.rows.pop(0)
                self._rowed = True
                if not self.rows or self.rows[0][0] > now:  # after a stall: the newest row, never the missed ones
                    self.sent.append((self._at_the_port(self.link.send, "SETPOINT", fields), fields))
            if not self.beating:
                self._away_s = math.inf
            elif now >= self._next_beat:
                self._beat()
            self._listen()
            if until is not None and until():
                return True
            # a pass in which this computer stood still is not the last one: what the board said meanwhile lies there unread
            if self.clock.now() >= end and (now >= end or self.clock.now() - now < 5 * READ_TIMEOUT_S):
                return False

    def _listen(self):
        self._at_the_port(self.link._pump)
        for name, fields, at in self.link.pending:
            if name == "DIAG_CURRENTS":          # it belongs to the STATE before it; when that one got lost, to nothing
                if self._state is not None and self._state["board_us"] == fields["board_us"]:
                    self._state["current"] = fields["current"]
                continue
            if name == "STATE":
                fields = self._state = dict(around_goals(fields), current=[spec.CURRENT_UNREAD] * N)
                self.torque_mask = fields["torque_mask"]
            elif name == "EVENT" and code_name(fields["code"]) == "collision":
                self.trips.append(trips.Trip(fields, self.trip_facts, case=self.case, grams=self.payload_g))
            self.heard.append((at, name, fields))
        self.link.drain()

    def stall(self, seconds):
        """The host is gone for ``seconds``: it reads nothing and writes nothing."""
        self._away_s += seconds
        self.clock.sleep(seconds)

    def asks(self, ask):
        """``ask`` for a program that may put a question while the arm is under power: the question says what the board does
        meanwhile. ``NotDone`` when the answer came after it had done so."""
        def asked(question):
            if not self.torque_mask:
                return ask(question)
            words = UNDER_POWER_UNHEARD
            try:                          # when the cable is out they count from the last word that went through
                if self.link is not None:
                    if self.beating:
                        self._beat()      # the last question may have taken most of the minutes
                    if self.catch_up():
                        if not self.state()["torque_mask"]:
                            return ask(question)
                        words = UNDER_POWER
            except (OSError, BenchStop):
                pass
            answer = ask(words + question)
            self._away_s = math.inf
            if self.clock.now() - self.last_heartbeat >= HOLD_S:
                raise NotDone(f"the answer took longer than the {HOLD_S / 60:.0f} minutes the board holds the arm without a "
                              "word")
            return answer
        return asked

    # ── what the board said ────────────────────────────────────────────────
    def mark(self):
        return len(self.heard)

    def named(self, name, since=0):
        return [f for _at, n, f in self.heard[since:] if n == name]

    def events(self, since=0):
        return [(code_name(f["code"]), f) for f in self.named("EVENT", since)]

    def event(self, code, seconds, since=0):
        """The first EVENT ``code`` from index ``since`` on, waited for up to ``seconds``; or None."""
        at, found = since, None

        def look():
            nonlocal at, found
            while found is None and at < len(self.heard):
                _arrival, name, fields = self.heard[at]
                at += 1
                if name == "EVENT" and code_name(fields["code"]) == code:
                    found = fields
            return found is not None

        self.run(seconds, until=look)
        return found

    def state(self, seconds=1.0):
        """A STATE that arrives from now on, and in whose cycle every servo was heard. When none comes in time, or the board asks no servo now, the newest there
        is, as ``Unheard``."""
        mark = self.mark()

        def enough():
            return any(not f["missed_mask"] or STATE_NAME.get(f["kernel_state"]) in ASKS_NO_SERVO for f in self.named("STATE", mark))
        self.run(seconds, until=enough)
        states = self.named("STATE", mark)
        if not states:
            raise BenchStop("the board sends no STATE")
        return next((f for f in reversed(states) if not f["missed_mask"]), None) or Unheard(states[-1])

    def catch_up(self):
        """While a question waited nobody read the port: what lies there is as old as the question. False when the board does not answer."""
        mark = self.mark()
        self._at_the_port(self.link.send, "PROBE")
        return self.run(hat_link.LOOK_S, until=lambda: any(name == "PROBE_ACK" for _at, name, _fields in self.heard[mark:]))

    def seen(self):
        """``bench_bus.Seen``: what the servos say of their torque now, through the board (``hat_link.torque_said``); None when it does not tell."""
        if not self.catch_up():
            return None
        since_us, mark, found = self.state()["board_us"], self.mark(), []

        def told():
            found[:] = [hat_link.torque_said(f["board_us"], f["servos"], since_us) for f in self.named("HEALTH", mark)]
            return found and not found[-1].silent
        self.run(hat_link.LOOK_S, until=told)
        return found[-1] if found else None

    def do(self, name, *, within_s=1.0, echo=False, **fields):
        """One command and its answer: the result's name ("ok", "latched", …); None when no ACK came. The one way out for everything that can move
        the arm, and shut for it while ``port_was_gone``. ``echo``: with an ``_echo`` behind it in the same write (``arrived``)."""
        if self.port_was_gone and (name in ("ENERGISE", "TRAJ") or name == "MODE" and fields["mode"] != G.MODE_HOLD):
            raise PortGone(UNTYPED)
        if name in NAMES_STOPS and not self.link.stops:
            self.state()                                 # a session that has just begun: the order names what a STATE told of
        if self.beating and self.clock.now() - self.last_heartbeat > SILENT_S / 2:       # this computer stood still, or worked long: the board takes no command from one it has
            self._beat()                                                                 # not heard for a second
        behind = [self._echo()] if echo else []
        self.last_command += 1
        cid = self.last_asked = self.last_command
        mark = self.mark()
        if name == "ENERGISE":
            self.asked = True
            bench_bus.POWER.asked()
        self._at_the_port(self.link.send_together, (name, dict(fields, cmd_id=cid)), *behind)

        def answers():
            return [f for f in self.named("ACK", mark) if f["cmd_id"] == cid]
        self.run(within_s, until=answers)
        self.ack = next(iter(answers()), None)
        return None if self.ack is None else code_name(self.ack["result"])

    def must(self, name, **fields):
        result = self.do(name, **fields)
        if result != "ok":
            raise BenchStop(f"{name} was answered {result}")

    # ── the two clocks ─────────────────────────────────────────────────────
    def compare_clocks(self, rounds=40):
        """Learns ``board_time``: the fastest STATE and the fastest PROBE round trip of the next ~0.5 s. A link that is too uneven for it is
        remembered (``uneven``) for whoever judges by it; the board's clock is wrong only when the link cannot explain it."""
        trips, lost = [], 0
        if self.do("CLEAR_LATCH", mask=0) is None:       # a PROBE has no number: its answer is known by the order, once none from before is under way
            self.uneven = "the link is uneven: a command got no answer within a second"
            return
        mark = self.mark()
        while len(trips) < rounds:
            sent = self._at_the_port(self.link.send, "PROBE")
            got = self._at_the_port(self.link.wait, lambda n, f: n == "PROBE_ACK", 1.0)
            if got is None:
                lost += 1
                if lost == LOST_MOST or self.do("CLEAR_LATCH", mask=0) is None:
                    self.uneven = f"the link is uneven: {lost} of {len(trips) + lost} questions got no answer within a second"
                    return
                continue
            trips.append(got[2] - sent)
            self.run(0.012)
        states = [at * 1e6 - f["board_us"] for at, n, f in self.heard[mark:] if n == "STATE"]
        if not states:
            raise BenchStop("the board sends no STATE")
        trips.sort()
        self._offset_us = min(states)
        self._trip_us = trips[0] * 1e6
        now, boot = self.clock.now(), self.hello["boot_id"]
        if self._compared is None or self._compared[0] != boot:
            self._compared = (boot, now, self._offset_us, self._trip_us)
        elif now - self._compared[1] >= CLOCK_SPAN_S:
            _boot, then, offset_us, trip_us = self._compared
            # the fastest STATE of each comparison was under way for up to its fastest round trip
            most, least = self._offset_us - offset_us + trip_us, self._offset_us - offset_us - self._trip_us
            allowed = CLOCK_PPM * (now - then)
            if least > allowed or most < -allowed:
                raise BenchStop(f"the board's clock runs {(offset_us - self._offset_us) / (now - then) / 10_000:+.2f} % against this computer's: no "
                                "time of its can be judged")
            self.clock_proven = self.clock_proven or (most <= allowed and least >= -allowed)
        self.measured_jitter_us = int((trips[len(trips) * 9 // 10] - trips[0]) * 1e6)
        self.uneven = None if self.measured_jitter_us <= MAX_JITTER_US else \
            f"the link is uneven by {self.measured_jitter_us / 1000:.0f} ms, {MAX_JITTER_US / 1000:.0f} are the most"

    def need_steady_link(self):
        """For a case that judges by ``jitter_us``, before anything moves in it."""
        if self.uneven:
            raise Uneven(self.uneven)

    @property
    def jitter_us(self):
        """What a bar allows for the way of a stream's rows, as last measured. Too much of it would hide the very fault the bar is there to
        find, so then there is none, and the case has no verdict. How long a silence lasted needs none (``silence``)."""
        self.need_steady_link()
        return self.measured_jitter_us

    def need_clock(self, summary, cases):
        """Of a program that judges by the board's clock, at its end: as long as nobody has held that clock against another, ``cases`` are not done."""
        if not self.clock_proven and self.link is not None:
            self.compare_clocks()            # what lasted long enough proves it now
        if not self.clock_proven:
            for case in cases:
                if case in summary["cases"] and not summary["cases"][case]["failures"]:
                    summary["not_run"].setdefault(case, "the board's clock could not be held against this computer's in so short a run")

    def board_time(self, host_s):
        """The board's µs at which a frame written at ``host_s`` arrived there: this computer's clock less the
        smallest (arrival − board_us) seen — which still holds the fastest way up — plus the fastest round trip,
        both ways."""
        return host_s * 1e6 - self._offset_us + self._trip_us

    # ── motion ─────────────────────────────────────────────────────────────
    def powered(self, ask):
        """No servo answers the board: a question, and no result."""
        return hat_link.powered(self.hello, self.connect, ask, self.clock.sleep)

    def need_probe_ok(self):
        probe = code_name(self.hello["probe_code"])
        if probe != "ok":
            raise BenchStop(f"the board's probe says {probe}: provision or repair the arm first")

    def stand(self, ask, said):
        """The operator is told what will move (``announce.Announcement``) and types its word; then the arm stands at HOME."""
        self.powered(ask)
        self.need_probe_ok()
        found = self.seen()
        if found is not None and found.on:
            bench_bus.POWER.stands()
            self.say(bench_bus.ALREADY.format(bench_bus.named(found.on)))
        self.typed(ask, said.question())
        self.ready()

    def ready(self):
        """The arm energised and at HOME: the board's probe is ok, ENERGISE passes its guards, the glide its floor
        check. ``BenchStop`` with the reason otherwise."""
        self.need_probe_ok()
        self.clear_latches()
        self.energise()
        self.glide_home()

    def clear_latches(self):
        mask = self.state()["latch_mask"]
        if mask:
            self.must("CLEAR_LATCH", mask=mask)

    def energise(self):
        """ENERGISE, but never with a joint past the end of its position map: beyond the board's own margin (as beyond
        today's driver's) nothing refuses it, and the servo would turn the long way round, half a turn."""
        self.run(3 * self.period_s)       # a motion needs a heartbeat of this session first
        for j, tick in enumerate(self.state()["pos"]):
            past = hat_bars.past_the_end(tick, j)
            if past:
                raise BenchStop(f"joint {j + 1} stands {hat_bars.degrees(past):.1f} degrees past the end of its position "
                                "map: turn it back by hand until it stands inside its range, then start again")
        result = self.do("ENERGISE")
        self.state()
        if result != "ok":
            detail = self.ack["detail"] if self.ack else None
            raise BenchStop(f"ENERGISE was answered {result} (detail {detail}): move the named joints by hand a "
                            "little towards the middle and start again" if result in ("edge", "wrongway")
                            else f"ENERGISE was answered {result} (detail {detail})")

    def pose(self):
        return rad_of(self.state()["pos"])

    def held(self):
        return rad_of(self.state()["goal"])

    def glide_home(self):
        """The driver's HOME glide from where the arm stands, refused by the driver's own floor check."""
        start = self.pose()
        ok, _depth = self.driver["boot_home_floor_decision"](start)
        if not ok:
            raise BenchStop(self.driver["BOOT_HOME_FLOOR_REFUSAL_DE"])
        held = self.held()
        points = [(held, 0.0)] + self.driver["build_boot_home"](held)
        self.finish(self.send_path(points, G.TRAJ_PURPOSE_HOME), points[-1][1])

    def judge(self, points):
        """Refuses a path that leaves a joint's limits or brings any part below the table (the driver's box model)."""
        previous = None
        for q, _t in points:
            for j, (lo, hi) in enumerate(spec.JOINT_LIMITS_RAD):
                if not lo - 0.01 <= q[j] <= hi + 0.01:
                    raise BenchStop(f"joint {j + 1} would leave its limits: {q[j]:.3f} rad")
            if previous is not None:
                low = self.geometry.swept_lowest_z(previous[:5], q[:5], self.geometry.V1)
                if low is None or low < 0.0:
                    raise BenchStop(f"the path would bring the arm to {low} m: below the table")
            previous = q

    def start(self, points, purpose=G.TRAJ_PURPOSE_PROGRAM):
        """[(radians of the six joints, s)], judged and sent; the index in ``heard`` before it."""
        self.judge(points)
        return self.send_path(points, purpose)

    def send_path(self, points, purpose):
        mark = self.mark()
        waypoints = [(t, convert.waypoint_ticks(q)) for t, q in convert.subdivide(points)]
        for frame in convert.traj_frames(waypoints, purpose):
            self.must("TRAJ", **frame)
        return mark

    def finish(self, mark, seconds):
        if self.event("traj_done", seconds + 1.0, mark) is None:
            state = self.state()
            raise BenchStop(f"the motion did not end: state {STATE_NAME.get(state['kernel_state'])}, latches {latches(state['latch_mask'])}")
        self.run(0.3)                     # the servos arrive

    def play(self, points, purpose=G.TRAJ_PURPOSE_PROGRAM):
        self.finish(self.start(points, purpose), points[-1][1])

    def leg(self, target, seconds):
        """[(q, t)] of a program's leg from the goal the arm holds (the product's quintic, never faster than it)."""
        held = self.held()
        return [(held, 0.0)] + bench_arm.quintic_leg(held, list(target), seconds)

    def rest_failures(self):
        """What the arm itself shows once a motion is over: every torqued joint within its bar of the goal it was given."""
        state = self.state()
        if STATE_NAME.get(state["kernel_state"]) != "hold" or state["torque_mask"] != ALL_SERVOS:
            return []
        return hat_bars.rest_failures(state["goal"], state["pos"], self.bars, self.payload_g)

    # ── the board's memory ─────────────────────────────────────────────────
    def ring(self):
        """The board's last 10 s, one snapshot a cycle, oldest first (read again when some got lost on the way). The index on the wire
        is the cycle modulo 65 536, and one that lies ahead of the newest by up to a ring's length is answered with nothing, for a
        host that polls for what is new: asked from 0 the board gives no memory for 10 s in every 655, and part of one for 10 more
        (``diag.c::bp_ring_range``). So it is asked from an index older than all it holds, which it answers from its oldest on."""
        items, whole = {}, False
        for _ in range(3):
            older = (self.state()["cycle"] - 2 * RING_ITEMS) & 0xFFFF
            mark = self.mark()
            self.must("DIAG_STATE_RING", from_index=older, count=RING_ITEMS, within_s=3.0)
            got = self.named("DIAG_STATE_RING_ITEM", mark)
            items.update((f["board_us"], around_goals(f)) for f in got)
            whole = len(got) >= self.ack["detail"]
            if whole:
                break
        found = [items[t] for t in sorted(items)]
        if not whole and any(b["board_us"] - a["board_us"] > 1.5 * TICK_US for a, b in zip(found, found[1:])):
            raise Uneven("three times a part of the board's memory got lost on the way")
        return found

    # ── the end ────────────────────────────────────────────────────────────
    def release(self, ask):
        """The operator is asked for the word, then the torque goes off and is read back."""
        if not self.state()["torque_mask"]:
            return True                   # the board read every servo as off
        try:
            keyboard.go(ask, LIMP_AT_END)
        except NotDone:                   # the board let go before he answered
            pass
        return self.torque_off()

    def torque_off(self):
        """TORQUE_OFF, until the board and every servo that answers say so; said when one does not. One that says nothing is no servo that is
        off: the last look warns of it (``close``)."""
        for _attempt in range(TORQUE_OFF_ATTEMPTS):
            self.do("TORQUE_OFF", mask=ALL_SERVOS, reserved=0)
            seen = self.seen() if self.run(1.0, until=lambda: self.torque_mask == 0) else None
            if seen is not None and not seen.on:
                self.asked = False
                if seen.limp:
                    bench_bus.POWER.off()
                return True
        bench_bus.POWER.holds(bench_arm.TORQUE_OFF_FAILED, self.say)
        return False

    def limp(self, ask):
        """No servo with torque, as they say now, before his hands go to the arm: one that holds is let go by its word (also one
        that today's driver left standing: the board has found it), and a servo that does not say is asked about."""
        if self.state()["torque_mask"]:
            self.release(ask)
        hat_link.limp_first(self.seen, ask)

    def finish_session(self, ask):
        """Back to HOME and limp, when the arm still can; otherwise ``close`` leaves it holding. Without its port the session is over: a cable that
        comes back now brings nothing back into motion."""
        if self.link is None:
            return
        try:
            self.after_the_cable(ask)
            self.clear_latches()
            self.glide_home()
            self.release(ask)
        except (BenchStop, OSError) as exc:
            self.say(f"STOPPED: {exc}")

    def close(self):
        """The way out of every program, also a failed one: the arm is told to hold, never to fall. An ENERGISE that was on its way when the program
        was stopped is waited for: the board carries it out all the same. Then the servos are looked at (``bench_bus.Power.look``)."""
        seen = None
        try:
            if self.link is not None:
                if self.asked and not self.torque_mask:
                    self.run(ENERGISED_WITHIN_S, until=lambda: self.torque_mask)
                if self.torque_mask:
                    self.do("STOP", kind=G.STOP_KIND_HOLD_COMMANDED, reserved=0) or self.do("STOP", kind=G.STOP_KIND_HOLD_COMMANDED, reserved=0)
                seen = self.seen()
        except (OSError, BenchStop):
            pass
        if seen is None and self.torque_mask:
            bench_bus.POWER.holds(UNHEARD, self.say)
        else:
            bench_bus.POWER.look(seen, HOLDS_ALONE, self.say)
        self.disconnect()

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        self.close()


def ended_by(exc):
    """Who or what ended a program before its end. Everything that writes a record says it in these words: the sitting reads them (``records.ended``)."""
    return {"KeyboardInterrupt": "Ctrl+C", "EOFError": "a closed console", "BenchStop": f"its own stop: {exc}", "OSError": f"a cable or a port: {exc}"}.get(
        type(exc).__name__, f"a defect in this program ({type(exc).__name__}: {exc})")


def brief(numbers):
    """What of a case's numbers fits on the operator's screen: single values and short lists; the record has the rest."""
    short = {k: v for k, v in numbers.items() if not isinstance(v, dict) and not (
        isinstance(v, (list, tuple)) and (len(v) > N or any(isinstance(x, (dict, list, tuple)) for x in v)))}
    return "".join(f"\n    {k}: {v}" for k, v in short.items())


SAID_NOTES = 6


def stand_again(arm, ask):
    """Before the way home: the question when somebody was at the cable, and the arm back at HOME when an answer took too long and it let itself go."""
    with contextlib.suppress(NotDone):
        arm.after_the_cable(ask)
    if not arm.state()["torque_mask"]:
        arm.limp(ask)
        arm.typed(ask, LIMP_MEANWHILE)
        arm.ready()


def run_cases(arm, cases, one, between, keep=None, late=None, tells=None, measures=False):
    """Every case's ``one(case)`` = (numbers, failures, raw rows), then ``between()`` to be ready for the next; ``tells(case)``: what
    moves in it, said before. A case that this computer held up (``HatArm.held_up``, ``Uneven``) has no verdict, whatever it showed but for what is ``Certain``, and
    is run again, ``TRIES`` times in all; then it is NOT MEASURED. What such a try showed stays in ``summary["held_up"]``. A session that cannot go on, also one whose
    port fails, ends the list; what was found so far is kept, and ``keep(summary, rows)`` hears of it after every case. A port that is not there when a case asks for
    it ends the list at once, without a second try, and is not held against the board. After each case the arm must stand where
    ``between`` sent it, whatever the case itself judged; a program that ``measures`` the very numbers that bar rests on (X1, X2, X10) writes a miss down
    as a note. ``late()`` runs before ``between`` when the case was not done, or its port had gone while the arm held (``stand_again``). Ctrl+C, a closed console or a defect
    in the program end the list too: ``arm.ended`` holds the exception until the record is written (``write_record`` raises it).
    (summary, rows)."""
    summary = {"cases": {}, "failures": [], "not_run": {}, "notes": [], "not_measured": []}
    rows = []

    def without_its_port(exc, k):
        summary["not_run"].update({c: "the session ended before it" for c in cases[k + 1:]})
        arm.say(f"  {exc}" + (f"\n  {STILL_NOT_THERE}" if arm.link is None else ""))
        return summary, rows

    def ended(exc, left, first=None):
        arm.ended = exc
        summary["ended_by"] = ended_by(exc)
        arm.say(f"  ended by {summary['ended_by']}")
        summary["not_run"].update(dict.fromkeys(left, "the program was ended before it"))
        if first is not None:
            summary["not_run"][first] = f"the program was ended in it, by {summary['ended_by']}"
            summary["failures"] += [f"{first}: {f}" for f in arm.certain]          # what he has seen before he ended it

    def tripped():
        """Every trip that nobody has accounted for, in words, wherever it came: in a case, or on the way back from it. The board says it, and no silence of this computer
        brings one about; so it counts at once, and it is on the list whatever becomes of the case."""
        said = [Certain(f"{trip_said(trip.event)}. Did nothing touch the arm? Then it takes a sound arm for a collision") for trip in arm.trips]
        while arm.trips:
            arm.trips.pop(0).was(None)
        return said

    def tried(case):
        """(the numbers, the failures, the raw rows, why it was not done) of one run of it."""
        since, arm.case = arm.mark(), case
        arm.certain.clear()
        try:
            numbers, found, raw = one(case)
        except (BenchStop, OSError) as exc:
            arm.certain += tripped()
            if isinstance(exc, PortGone):
                raise
            if isinstance(exc, NotDone) and not arm.certain:
                return {}, [], [], exc
            numbers, found, raw = {}, [*arm.certain, *([] if str(exc) in arm.certain else [str(exc)])], []
        except BaseException:
            arm.certain += tripped()
            raise
        if arm.link is not None:
            with contextlib.suppress(OSError):
                arm.run(NEAR_S)           # a standstill in its last moment shows with the next heartbeat
        found = tripped() + found
        why = arm.held_up(since, found)
        if why is None:
            return numbers, found, raw, None
        summary.setdefault("held_up", {}).setdefault(case, []).append({"why": why, "failures": found, "numbers": numbers})
        found = [f for f in found if isinstance(f, Certain)]
        return {}, found, [], None if found else Uneven(why)

    def ready():
        """For the next one. When this computer held that up, too, it is done once more."""
        for time_ in range(1, TRIES + 1):
            since = arm.mark()
            try:
                return between()
            except PortGone:
                raise
            except BenchStop:
                why = arm.held_up(since)
                if why is None:
                    raise
            if time_ == TRIES:
                raise Uneven(why)
            arm.say(f"  {why}; once more")

    for k, case in enumerate(cases):
        for time_ in range(1, TRIES + 1):
            arm.say(f"{case} …" + (f" {tells(case)}" if tells else ""))
            try:
                numbers, found, raw, not_done = tried(case)
            except PortGone as exc:       # what he had seen before it went counts
                summary["not_run"][case] = str(exc)
                summary["failures"] += [f"{case}: {f}" for f in arm.certain]
                return without_its_port(exc, k)
            except BaseException as exc:  # noqa: BLE001 - Ctrl+C too: the record of what is done comes first
                ended(exc, cases[k + 1:], case)
                return summary, rows
            rows += raw
            summary["cases"][case] = dict(numbers, failures=found)
            summary["failures"] += [f"{case}: {f}" for f in found]
            summary["not_run"].pop(case, None)
            if not_done is not None:
                summary["not_run"][case] = f"NOT MEASURED ({time_} of {TRIES} tries): {not_done}" if isinstance(not_done, Uneven) else str(not_done)
            if isinstance(not_done, NotInFirmware):
                summary.setdefault("not_in_firmware", []).append(case)
            again = isinstance(not_done, Uneven) and time_ < TRIES
            arm.say("  " + ("FAILED: " + "; ".join(found) if found else f"no verdict: {not_done}. Once more" if again else
                            f"not done: {summary['not_run'][case]}" if not_done is not None else "ok") + brief(numbers))
            try:
                try:
                    if arm.link is None:          # the case gave the port away and ended before it took it back
                        arm.connect()
                    if late is not None and (not_done is not None or arm.port_was_gone and arm.torque_mask):
                        late()
                    ready()
                finally:
                    summary["failures"] += [f"after {case}: {f}" for f in tripped()]
                summary["notes" if measures else "failures"] += [f"after {case}: {f}" for f in arm.rest_failures()]
            except PortGone as exc:
                return without_its_port(exc, k)
            except Uneven as exc:                 # it could not even bring the arm back: nothing about the board, and nothing more today
                left = cases[k + (not_done is None):]
                summary["not_run"].update(dict.fromkeys(left, f"NOT MEASURED: {exc}, {TRIES} times on the way back"))
                summary["not_measured"] += left
                return summary, rows
            except (BenchStop, OSError) as exc:
                summary["failures"].append(f"after {case}: {exc}")
                summary["not_run"].update(dict.fromkeys(cases[k + 1:], "the session ended before it"))
                return summary, rows
            except BaseException as exc:  # noqa: BLE001
                ended(exc, cases[k + 1:])
                return summary, rows
            if keep is not None:
                keep(dict(summary, not_run=dict(summary["not_run"], **dict.fromkeys(cases[k + 1:], "the program ended before it"))),
                     rows)
            if not again:
                break
        summary["not_measured"] += [case] * isinstance(not_done, Uneven)
    return summary, rows


def verdict_of(summary, every_case):
    """„pass“ only when every case of the program ran and none failed."""
    summary["not_run"].update({c: "not asked for" for c in every_case if c not in summary["cases"]
                               and c not in summary["not_run"]})
    return "fail" if summary["failures"] else ("no_bar" if summary["not_run"] else "pass")


# ── what a program says before it moves the arm ─────────────────────────────
def leg_path(begin, end, seconds=1.2):
    return [(list(begin), 0.0)] + bench_arm.quintic_leg(list(begin), list(end), seconds)


def case_line(moves_of, case):
    """What moves in a case: ``moves_of(case)`` = (what, its paths in their order)."""
    what, paths = moves_of(case)
    return f"{what}; {announce.claw(*paths)}"


def announcement(what, word, moves_of, cases):
    """A program's announcement from the paths of its cases, the ways between them and from HOME."""
    paths, at = [], HOME
    for case in cases:
        mine = moves_of(case)[1]
        paths += [leg_path(at, mine[0][0][0]), *mine]
        at = mine[-1][-1][0]
    return announce.Announcement(what, announce.claw(*paths, leg_path(at, HOME)), announce.BOARD, word)


# ── the bench's motions ─────────────────────────────────────────────────────
REPLAY_S = 8.0
REPLAY_FPS = 30


def replay_pose(t):
    """The six joints ``t`` seconds into the bench's replay: every joint swings about HOME on its own rhythm, up to
    1.3 rad/s, easing in and out over a second; the arm stays clear of the table throughout."""
    ease = min(1.0, max(0.0, t), max(0.0, REPLAY_S - t))
    turn = 2 * math.pi * t
    swing = (0.6 * math.sin(0.25 * turn), 0.12 * math.sin(0.35 * turn), 0.125 * (1 - math.cos(0.2 * turn)),
             0.4 * math.sin(0.3 * turn), 0.5 * math.sin(0.4 * turn), -0.2 * (1 - math.cos(0.5 * turn)))
    return [home + ease * s for home, s in zip(HOME, swing)]


def replay_points():
    """The replay as the product sends one: a row a frame."""
    return [(replay_pose(i / REPLAY_FPS), i / REPLAY_FPS) for i in range(int(REPLAY_S * REPLAY_FPS) + 1)]


def caught_up(t, stall_s):
    """The way of a stream's goal after a stall of the computer ``t`` seconds into the replay: the newest row counts, and the arm goes there
    as fast as it can."""
    return announce.jump(replay_pose(t), replay_pose(t + stall_s))


def stream_rows(seconds, begin_s, teleop=False):
    """The first ``seconds`` of the replay as a SETPOINT stream (each row with its successor's slope, MD2), the first
    due at ``begin_s``; the last a rest frame. ``teleop``: as a leader's relay sends them, 100 bare rows a second."""
    if teleop:
        return [(begin_s + i / 100, {"seq": i, "tick": convert.command_ticks(replay_pose(i / 100)), "v_ff": [0] * N,
                                     "span_us": 0}) for i in range(int(seconds * 100) + 1)]
    n = int(seconds * REPLAY_FPS)
    rows = []
    for i in range(n + 1):
        here, after = replay_pose(i / REPLAY_FPS), replay_pose((i + 1) / REPLAY_FPS)
        slope = None if i == n else [(b - a) * REPLAY_FPS for a, b in zip(here, after)]
        f = convert.setpoint_frame(here, slope, 0.0 if i == n else 1.0 / REPLAY_FPS)
        rows.append((begin_s + i / REPLAY_FPS, {"seq": i, "tick": f.tick, "v_ff": f.v_ff, "span_us": f.span_us}))
    return rows


# ── records (appendix proofs §1.2) ──────────────────────────────────────────
STATE_HEADER = ["part", "t_mono_ns", "board_us", "kernel_state", "mode", "torque_mask", "latch_mask"] + \
    [f"{what}_{unit}_id{sid}" for sid in IDS for what in ("pos", "goal") for unit in ("tick", "rad")]


def state_rows(part, items, arm):
    """The raw rows of snapshots (ring items or STATEs): the ticks as the servos read them, 0 to 4095. ``t_mono_ns`` is
    this computer's clock at the board's time, by ``compare_clocks``."""
    out = []
    for f in items:
        row = [part, int((f["board_us"] + arm._offset_us) * 1000), f["board_us"], STATE_NAME.get(f["kernel_state"]),
               f["mode"], f["torque_mask"], f["latch_mask"]]
        for j in range(N):
            for ticks in (f["pos"][j] % spec.TICKS_PER_REV, f["goal"][j]):
                row += [ticks, round(convert.tick_to_rad(ticks, spec.JOINT_SIGNS[j]), 5)]
        out.append(row)
    return out


def add_arguments(parser, port_required=True):
    parser.add_argument("--port", required=port_required, help="the HAT's ESP32 port (Windows: COMn)")
    parser.add_argument("--bench", action="store_true", help="I am at the bench, a hand near the 12 V switch (required)")
    hat_link.add_rig_arguments(parser)


LIMP_AT_END = announce.limp(announce.BOARD)
LIMP_MEANWHILE = "The arm has fallen limp by itself. Lay it forward on the cushion as before a lesson. " +     announce.again(announce.FIRST_GLIDE + " Then the program goes on.", "home")


def image_of(ack):
    """The image that is on the board, as its own version says it: „b1“ (prod), „b1-bench-254t“ (Acceleration 254, the
    tracker on)."""
    return ack["fw_version"]


def acceleration_of(ack):
    """What a ``bench`` image writes as ``Acceleration`` in every motion; a prod image writes the arm spec's."""
    found = re.search(r"-bench-([0-9]+)t?$", image_of(ack))
    return int(found.group(1)) if found else spec.ACCELERATION_MOVING


def tracker_of(ack):
    return bool(ack["features"] >> G.FEATURES_BIT_TRACKER & 1)


def need_image(arm, *, tracker=None, bench=True):
    """Stops a program on an image it cannot use, before anything moves, and says which to flash."""
    ack = arm.hello
    if bench and ack["variant"] != G.VARIANT_BENCH:
        raise BenchStop(f"this program needs a bench image, the board runs {image_of(ack)}: flash one (native/bench/flash_image.py)")
    if tracker is not None and tracker_of(ack) != tracker:
        raise BenchStop(f"this program needs an image {'with' if tracker else 'without'} the tracker, the board runs {image_of(ack)}")


def cases_run(gate, script, arm, args, started_at, ask, *, parameters, bar, cases, every_case, one, between, tells=None, measures=False,
              tables=lambda rows: {"ring": (STATE_HEADER, rows)}, done=None, finish=None, judge=verdict_of, image=None):
    """The cases run (``run_cases``), the record saved after every one, judged and written: ``(verdict, summary)``.
    ``done()`` is what a program still asks him once every case is over, before signals are held back; ``finish(summary, rows)``
    adds what is known only from all of the cases, and asks nothing. What ended the run early, and a defect in ``finish``, is
    raised again once the record is written. ``image``: the name the record gives the board's image, for a program that
    changes it (P7)."""
    about = dict(parameters, port=args.port, trial=getattr(args, "trial", None), **hat_link.image_words(arm.hello))
    about["image"] = image or about["image"]
    facts = dict(started_at=started_at, rig=hat_link.rig_from(args, arm.hello),
                 firmware=hat_link.firmware_of(arm.hello, args.image_sha256), parameters=about, proposed_bar=bar, notes=args.notes,
                 records_dir=args.records_dir)
    for folder in record.adopt_open(args.records_dir):
        arm.say(f"an earlier run ended without a word; its record up to then: {folder}")
    arm.bars = hat_bars.of_arm(records.load(args.records_dir), args.arm_serial)
    keeper = record.Keeper(gate, script, say=arm.say, **facts)
    arm.trip_facts = trips.facts(args, gate, run=parameters.get("run"), rig=facts["rig"], image={"image": about["image"], "git_sha": about["git_sha"]}, say=arm.say)
    summary, rows = run_cases(arm, cases, one, between, keep=lambda s, r: keeper.save(s, tables(r)), tells=tells, measures=measures,
                              late=(lambda: stand_again(arm, ask)) if arm.torque_mask else None)
    if done is not None and arm.ended is None:
        try:
            done()
        except (KeyboardInterrupt, EOFError) as exc:
            arm.ended = exc
            arm.say(f"  ended by {ended_by(exc)}; what was measured is still worked out and recorded")
    late = []
    with record.signals_held(late):
        try:
            if finish is not None:
                finish(summary, rows)
        except Exception as exc:  # noqa: BLE001 - the cases are measured: their record comes first
            arm.ended = arm.ended or exc
            summary["failures"].append(f"the evaluation failed: {type(exc).__name__}: {exc}")
        summary["hangs"] = hat_bars.hangs(summary["failures"]) or None
        verdict = judge(summary, every_case)
        try:
            folder = record.write_record(gate, script, summary=summary, verdict=verdict, raw_tables=tables(rows), ask=ask, **facts)
        except record.DiskRefused:
            arm.say(json.dumps(summary, default=repr))      # the last place left
            raise
        keeper.done()
    notes = summary["notes"]
    # an arm that hangs low fails the same way in every case: one sentence says it, the record has them all
    arm.say(f"{gate}: verdict by script {verdict}" + ("" if summary["hangs"] else "".join(f"\n  - {f}" for f in summary["failures"]))
            + "".join(f"\n  note: {n}" for n in notes[:SAID_NOTES])
            + (f"\n  and {len(notes) - SAID_NOTES} more notes, in the record" if len(notes) > SAID_NOTES else "")
            + (f"\n{hat_bars.hanging(summary['hangs'])}" if summary["hangs"] else "") + f"\nrecord: {folder}")
    if arm.ended is not None or late:
        raise arm.ended or late[0]
    return verdict, summary


@bench_bus.says_why
def main(run, args, gate, script, parameters, opener=None):
    """What the programs' ``main`` share: the bench flag, the record's fields checked, the question, the session,
    the exit code (0 when it came to its end, 1 when what it judged failed, 2 when it broke off, 130 when he broke it off)."""
    bench_bus.require_bench(args)
    started_at = hat_link.utc_now()
    try:
        record.preflight(gate, script, started_at=started_at, rig=hat_link.rig_from(args), parameters=parameters,
                         notes=args.notes, records_dir=args.records_dir)
    except record.RecordRefused as exc:
        print(f"STOPPED: {exc}")
        return 2
    with HatArm(opener or (lambda: hat_link.open_port(args.port, timeout=READ_TIMEOUT_S))) as arm:
        try:
            verdict = run(arm, args, started_at)
        except (BenchStop, record.RecordRefused, OSError) as exc:
            why = arm.held_up()
            arm.say(f"STOPPED: {exc}" + (f" ({why})" if why else "") + (f". {QUIETER}" if why or isinstance(exc, Uneven) else ""))
            return 2
        except (KeyboardInterrupt, EOFError):
            if getattr(args, "trial", None):
                arm.say(trial.still_open(args.records_dir))
            raise
    return 1 if verdict == "fail" else 0
