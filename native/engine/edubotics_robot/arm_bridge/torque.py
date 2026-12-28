# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The arm's power (spec C, C4-09; owner: PLAN §2.4 „Boot“, „Energise“).

``Services``: ``/v1/set_torque`` and its alias, as the driver served them. ``Power``: every torque-on of the native app.

**Every torque-on goes through ``Power._look_and_ask``**, whoever wants it, and nothing else asks the board for one. It takes
a reading, lets the driver look at it (``driver.look``), holds what the request set out with against the present
(``Rail.generation``) and asks. Between the reading and the request nothing may wait: twice a wait stood there, and what a
hand or the STOP key did in it was not seen. Whatever takes time comes before it, the word to the station too
(``arm_watch.py``: no torque comes on that the station has not heard of, or that nobody holds), and what was said and then
does not happen is taken back (``coming``).

**The look**: a limp arm is hands' to turn, and a servo that is switched on far outside its window turns the joint back through
up to half a circle. Without a reading there is no torque: what nobody sees nobody switches on, and why it cannot be seen is
said instead. An arm that stands under power is not looked at. One torque-on of a limp arm is let through unseen: the one after
the student's own „off“ (``in_the_hand``): today's product looks at every start and never there, and so it stays (owner,
2026-12-24). An arm that lost its power in any other way, by the 12 V, a cable, a restarted board or the board's own five
minutes, is looked at again: today that needs a new start, and a start looks.

**An arm that is held gets no torque-on**, whoever asks: the node does before each jog and each program. It sets every goal to the
reading (SPEC-B 5.3); an arm hangs a little below its goals, and with each torque-on it would sink by as much. One that still goes
the last bit of its way would be stopped there. So the first reading that shows it held is the answer: the station has nothing to
hear, and nobody waits for his turn. A PC that stood still in one of those waits refused a jog for nothing. **A reading shows it** when

* all six servos are under power by the board's word, on their way or at rest, and no latch of a lost torque stands (``_holds``);
* it was true after the question was asked: ``Readings.after`` goes by ``measured_s``, which errs to the old side, and a reading of a
  board that has just begun anew has no date yet and does not count;
* it was true after the last „off“ was answered (``has_power``), and there is none while one is on its way or got no answer in time;
* nobody has let go or stopped the arm since he who asks set out: whoever does has a number of the rail before the board hears of it,
  and that number is looked at behind the reading; so is the count of the „off“s, for one may have its number and not be asked for yet.

Where nobody could look at the arm in time, the last reading speaks for the node, never for a torque-on (``held_just_now``): no older
than the board's own patience, from after the last „off“ was answered, and nothing has happened to the arm or the link since.

**By itself the arm comes under power once, at the start a student asked for** (``asked_for``), because it sinks without. A
refusal is tried again as the driver does it: what may pass three times, 1.0 s apart, one try to a tick; a look that found a
joint turned too far, or nobody to look at, every five seconds until it is right, as the driver's own start waits. A servo
that is found again is one more reason to try at once. When it worked once, or a student decided, nothing here switches the
arm on any more, nor in a pair that came back by itself: whoever holds the limp arm would feel it stiffen. And never against
the STOP key, nor where it would wipe out why the board let go of the arm (``LEFT_ALONE``).

**An „off“ waits for nobody.** The arm link takes it before whatever is queued there, and a torque-on asked before it never lands
after it (``board_client``: the priority lane). One that would be asked after it is not asked: ``let_go`` counts first and asks then,
and the torque-on looks at that count in the step that gives it its place in the pipe (``energise`` of spec B's client). Both only put
themselves in a queue there, so a pipe that is full holds back neither, and what is written behind a torque-on is the „off“. The
board could not tell: it counts what it stopped by itself, and an „off“ is the student's (``kernel.c::latch``).

What stands between the arm and its power is on the System page and in the activation until it is gone; a reading that shows
the arm under power is the end of it, whatever the last answer was."""

from __future__ import annotations

import threading
import time
from typing import NamedTuple, Optional

from std_srvs.srv import SetBool

from edubotics_robot import texts_de
from edubotics_robot.arm_bridge import driver
from edubotics_robot.arm_bridge.link_iface import ON_A_PATH, STOPPED_SINCE, Answer

ALIAS = "/dynamixel_hardware_interface/set_dxl_torque"
MAY_PASS = frozenset({"read", "read_after_energise", "not_probed", "busy"})
THE_BOARDS_LOOK = frozenset({"band", "edge"})                 # it saw a joint that was turned behind ours, and did nothing
FAULTS = frozenset({"provision_fault", "bus_silent", "boot_probing"})
# The first three an ``energise`` clears on the board; the last is somebody's word.
LOST_POWER = frozenset({"idle_torque_off", "runaway", "servo_torque_lost"})          # only an arm that was stiff gets one
LEFT_ALONE = LOST_POWER | {"stop_key"}
HELD = ON_A_PATH | {"hold"}
ATTEMPTS, RETRY_S = driver.node.BOOT_TORQUE_ON_ATTEMPTS, driver.node.BOOT_TORQUE_ON_RETRY_S
LOOK_AGAIN_S = 5.0                           # as ``feetech_arm_node.main`` waits between two probes
UNREAD_S = driver.node.READ_FAIL_STOP_S      # without a whole reading for this long the board looks for its servos anew
READING_S = 1.2                              # a new one is waited for as long as the board waits for us (1 s), and a little: a PC that
#                                              stands still for less costs nobody a press. A dead cable the port tells
AGE_S = 0.5                                  # fifty cycles: what an older one says of the arm is not how it is now
BEFORE_S = 1.5                               # what a torque-on waits for before it asks: another one, readings, the station
NODE_BEFORE_S = 0.5                          # the node gives its torque service 3.0 s, and the request alone may take 2.0
SAID_S = 0.1                                 # of either: the word to the station, which a wait for a reading leaves it (5 ms, measured)
SEEN_S = 0.1                                 # what a lost answer did, by a reading from after it; the arm link waited 1 s
#                                              for it, and in that time all six servos were read (``servo_torque``)
OVERTAKEN = Answer(False, "overtaken", texts_de.OVERTAKEN_DE)
NOT_NOW = Answer(False, "station_silent", texts_de.STATION_SILENT_DE)
# Nobody has looked at the arm: no reading came, or the time was over before it was its turn, because another torque-on was on its way, a
# movement was being handed over, or the station could not be told. An arm link that is gone and a silent board have codes of their own.
NOBODY_LOOKED = frozenset({"no_readings", "station_silent"})
SAY_NOTHING_OF_THE_ARM = NOBODY_LOOKED | {"overtaken"}       # so while the rail is shut the card's sentence is the reason


class LetGo(NamedTuple):
    """An „off“ of the student that the board confirmed, for an arm that was under power as a whole until then. One of which
    a servo or two held was never the student's to guide: the others hung where nobody had looked at them."""

    at: float                    # when it was confirmed
    happened: int                # how much had happened to the arm when it was asked for


class Services:
    def __init__(self, rail, power, motions, over) -> None:
        """``over(code, sentence, since=…)``: a motion of the node's is over (``Events.over``)."""
        self._rail, self._power, self._motions, self._over = rail, power, motions, over

    def attach(self, node, group) -> None:
        for name in (driver.node.TORQUE_SERVICE, ALIAS):
            node.create_service(SetBool, name, self.on_request, callback_group=group)

    def on_request(self, request, response):
        since = self._rail.generation            # before the first wait
        by_the_node = self._motions.asks_for_the_torque()
        if by_the_node and request.data:
            answer = self._for_the_node(since)
        else:
            if not request.data:                 # before it has its number, for ``Power.tick`` reads that first
                self._power.by_itself = False
            if not by_the_node and self._motions.under_way():
                since = self._over("torque", texts_de.ARM_LET_GO_DE, since=since)
            else:
                since = self._rail.interrupted(since=since)
            answer = self._power.now(since, NODE_BEFORE_S) if request.data else self._power.let_go()
        if answer.code == "no_readings" and answer.sentence_de == driver.agent.MSG_NO_JOINTS:
            answer = NOT_NOW                     # half a second is no fault of the arm's: the next try goes, and a restart helps nobody
        response.success, response.message = answer.ok, answer.sentence_de
        return response

    def _for_the_node(self, since: int) -> Answer:
        """Before a jog and a program, and when somebody locks the arm again, which the node never refuses. That interrupts nobody,
        so it takes no number, and a movement that goes out meanwhile overtakes it.

        Nobody could look at the arm within ``NODE_BEFORE_S``, for the PC stood still for a moment, and the last reading had it under power:
        then it needs no torque-on, and the board judges the motion as it judges every other. Not while the rail is shut: there it is
        known why.

        What is looked at after a „no“ is for the words alone, and no torque-on comes of it: for an arm that is another's and was
        under power just now, and for a jog unless the arm is known to be limp, it is „yes“. The rail refuses what comes next with the
        sentence that leads out; a „no“ would send the student to restart the environment, and the node would keep the hand control
        for half a minute."""
        answer = self._power.now(since, NODE_BEFORE_S, self._is_anothers)
        if not answer.ok:
            if answer.code in NOBODY_LOOKED and not self._rail.shut_de and self._power.held_just_now():
                return Answer(True)
            if self._is_anothers() and (self._power.there(AGE_S) or self._motions.by_hand() and not self._power.limp()):
                return Answer(True)
        if answer.ok or not (shut_de := self._rail.shut_de):
            return answer
        return answer._replace(sentence_de=texts_de.plain(
            shut_de if answer.code in SAY_NOTHING_OF_THE_ARM else texts_de.over(answer.sentence_de)))

    def _is_anothers(self) -> bool:
        """The arm is a way home's, a program's, or nobody's until the next activation. Under power it needs none from here, and a
        torque-on would stop what moves it."""
        return bool(self._rail.claimed or self._rail.shut_de or self._motions.a_program())


class Power:
    def __init__(self, link, readings, generation, turn, take_back, asked_for: bool, *, held, unseen, tell, changed, stiff) -> None:
        """``generation()``: the number of whoever moved or stopped the arm last. ``turn(within_s)``, ``take_back()``: the rail's.
        ``asked_for``: a student's click brought this environment up. ``held()``: heartbeats reach the board. ``unseen()``: why
        there is no reading. ``tell(within_s)``: whether the station has heard that the torque is ``coming`` to an arm that is held.
        ``changed()`` is called when ``refusal`` is another one, ``stiff()`` when the arm came under power by itself."""
        self._link, self._readings, self._generation, self._turn, self._take_back = link, readings, generation, turn, take_back
        self._held, self._unseen, self._tell, self._changed, self._stiff = held, unseen, tell, changed, stiff
        self.refusal: Optional[Answer] = None    # what stands between the arm and its power
        self._by_the_look = False                # and it is a look's: nobody asked the board
        self._asking = threading.Lock()          # one torque-on at a time
        self._offs = 0                           # how often a student let go of the arm
        self.by_itself = asked_for               # until it worked once, or a student decided
        self._left = ATTEMPTS                    # tries
        self._next = 0.0
        self._let_go: Optional[LetGo] = None     # the last of them
        self._off_at, self._off_lost = float("-inf"), False      # when it was answered; while one is on its way, and when no answer came, never
        self._happened = self._shown = 0         # restarts, faults, silences, power or a connection lost; it only grows. Up to the last reading
        self._stiff_at = float("-inf")           # the last reading with a servo under power: the end of a hand guiding
        self._whole_at = float("-inf")           # … with all of them: the beginning of one
        self.coming = False                      # the torque was asked for, and no reading shows yet what came of it
        self._asked_at = self._answered_at = float("inf")
        self._stood_at = 0.0                     # since when ``refusal`` stands
        self._probing = False                    # the board looks for its servos, or did when the last reading came
        self._before_this = None                 # the last reading

    @property
    def in_the_hand(self) -> bool:
        """Limp by the student's „off“, and nothing happened to the arm since. Worked out each time it is asked: nobody sets it, so
        nobody puts an old answer back (a board had restarted while a second „off“ was on its way)."""
        off = self._let_go
        return off is not None and off.happened == self._happened and self._stiff_at <= off.at

    def now(self, since: int, before_s: float = BEFORE_S, is_anothers=lambda: False) -> Answer:
        """One try, for a student who set out with ``since``; what came of it stands. ``is_anothers()``: somebody has the arm whom a
        torque-on would stop. Asked in the rail's turn, where nobody takes it, and judged there by the reading of that moment: a
        look before that grows old, and after a standstill of the arm link it let a torque-on into the movement that ran."""
        by = time.monotonic() + before_s
        if not self._asking.acquire(timeout=before_s):
            return NOT_NOW
        try:
            return self._try(since, by, is_anothers)[0]
        finally:
            self._asking.release()

    def has_power(self, reading) -> bool:
        """What everybody asks who wants to know it, and nobody asks the reading (``test_arm_bridge_link.py`` has the fence): by the board's
        word, and from after the last „off“ was answered. One that is on its way may lie in a pipe that stands still, behind readings
        that show the arm held; for who trusts them the arm falls out of the hand he takes away."""
        return reading is not None and reading.torqued and reading.measured_s > self._off_at

    def _holds(self, reading) -> bool:
        """It is under power, and nothing stands that only a torque-on clears."""
        return self.has_power(reading) and reading.state in HELD and not reading.latches & LOST_POWER

    def _look_and_ask(self, since: int, by: float, anothers: bool, offs: int) -> tuple:
        """``(the answer, whether the board did anything)``. The one way to the arm's power, in the rail's turn: the board stops a
        movement for it. NOTHING here may wait but the first line, nor may what it calls (``test_arm_bridge_every_wait.py``). What comes
        behind that line all the same the board sees: a stop by the reading's ``stops``, a joint by its own look. Not an „off“, which is no
        stop to it: ``offs`` is how many there were, and one more keeps the torque-on out of the pipe."""
        reading = self._new_reading(by)
        refusal = self._refusal(reading)
        if refusal is not None:
            return refusal, False
        if anothers and self.has_power(reading):
            return Answer(True), False
        if self._generation() != since or self._offs != offs:    # an „off“ has its number a moment before it is asked for
            return OVERTAKEN, False
        if self._holds(reading):                 # by now: somebody else's torque-on was first
            return Answer(True), False
        knew = (reading or self._readings.newest).stops          # without one it is in the hand, and was read before
        asked = time.monotonic()
        answer = self._link.energise(knew, lambda: self._offs != offs)
        if answer.code == STOPPED_SINCE or answer.overtaken:
            return OVERTAKEN, False
        if answer.ok and self._off_lost:         # it lay before this one in the pipe, so it is through
            self._off_at, self._off_lost = asked, False
        return answer, answer.code not in THE_BOARDS_LOOK

    def _try(self, since: int, by: float, is_anothers=lambda: False) -> tuple:
        """``_look_and_ask``, and what goes before it and comes of it. The first look here is only for what is said: the
        station hears of no torque that a joint forbids anyway."""
        offs, asked, guided, set_out = self._offs, False, self.in_the_hand, time.monotonic()
        reading = None if guided else self._new_reading(by)      # who has the arm in the hand waits for no look
        answer = None if guided else self._refusal(reading)
        if self._holds(reading) and self._generation() == since and self._offs == offs:
            answer = Answer(True)
        if answer is None:
            self._asked_at, self._answered_at, self.coming = time.monotonic(), float("inf"), True
            answer = NOT_NOW
            if self._tell(max(0.0, by - time.monotonic())):
                with self._turn(by - time.monotonic()) as mine:
                    if mine:
                        answer, asked = self._look_and_ask(since, by, is_anothers(), offs)
            self._answered_at = time.monotonic()
            if not asked:
                self.coming = False              # the next row says so (``Rows`` looks twice a second)
            elif self._offs != offs:             # it was asked in the very moment of an „off“, which is the last word
                self._link.torque_off()
                if (off := self._let_go) is not None and (guided or off.at >= set_out):      # stiff for a moment after it
                    self._let_go = off._replace(at=time.monotonic())
                return OVERTAKEN, True
            elif answer.code == "busy":
                if self._seen(self.has_power):
                    answer = Answer(True)
                else:                            # the student reads a „no“, and may take the limp arm into his hands
                    self._take_back()
        if answer.ok:
            self.by_itself = False
        if answer is not OVERTAKEN:
            self._stands(None if answer.ok else answer, by_the_look=not asked)
        return answer, asked

    def _new_reading(self, by: float):
        now = time.monotonic()
        return self._readings.after(now, min(READING_S, max(0.0, by - SAID_S - now)))

    def _refusal(self, reading) -> Optional[Answer]:
        """Why the board is not even asked. It computes and waits for nothing."""
        if self.in_the_hand or self.has_power(reading):
            return None
        if reading is None:
            return self._unseen()
        found = driver.look(reading.position)
        return None if found.code == "ok" else Answer(False, found.code, found.sentence_de)

    def _seen(self, wanted) -> bool:
        """The answer was lost: what the arm is now."""
        return self._readings.after(time.monotonic(), SEEN_S, wanted) is not None

    def limp(self) -> bool:
        """The arm is there, and by the last reading some of its servos are without power."""
        sample = self._readings.newest
        return sample is not None and not sample.torqued

    def wanted(self) -> bool:
        """The arm is there, and nothing says that it is under power now: it is limp, or somebody has let go, the board has restarted or a
        servo has lost its power since the last reading."""
        sample = self._readings.newest
        return sample is not None and not (self.has_power(sample) and self._happened == self._shown)

    def there(self, no_older_than_s: float) -> bool:
        """The last reading had the arm under power."""
        return self.has_power(self._readings.now(no_older_than_s))

    def held_just_now(self) -> bool:
        """The last reading shows it, and nothing happened after it that a new one would show."""
        return self._holds(self._readings.now(READING_S)) and self._happened == self._shown

    def let_go(self) -> Answer:
        """The student does without power, and nobody but a student brings it back."""
        self._offs += 1
        self._off_at = float("inf")
        self.by_itself = False
        self._stands(None)
        happened, asked_at, held = self._happened, time.monotonic(), self._readings.now(AGE_S)
        answer = self._link.torque_off()
        if answer.code == "busy" and self._seen(lambda sample: sample.powered is False):
            answer = Answer(True)
        if answer.ok:
            self._off_at = time.monotonic()
        self._off_lost = not answer.ok
        if answer.ok and (held is not None and held.whole or self._whole_at > asked_at):
            self._let_go = LetGo(time.monotonic(), happened)
        return answer

    def _stands(self, refusal: Optional[Answer], by_the_look: bool = False) -> None:
        self._by_the_look = by_the_look
        self._stood_at = time.monotonic()
        if refusal != self.refusal:
            self.refusal = refusal
            self._changed()

    def on_sample(self, sample) -> None:
        """On the link's thread. A silent bus gives no whole reading, so its probe shows as a gap."""
        before, self._before_this = self._before_this, sample
        if sample.measured_s > (self._asked_at if sample.torqued else self._answered_at):
            self.coming = False
        if sample.powered:
            self._stiff_at = sample.measured_s
        if sample.whole:
            self._whole_at = sample.measured_s
        if self.refusal is not None and self.has_power(sample) and sample.measured_s > self._stood_at:
            self._stands(None)
        lost = sample.state in FAULTS or before is None or self._silent_s(before, sample) >= UNREAD_S
        if lost or sample.boot_id != before.boot_id or sample.latches & LOST_POWER:
            self._happened += 1
        self._shown = self._happened
        if lost:
            self._probing = True
        elif self._probing:
            self._probing, self._next, self._left = False, 0.0, ATTEMPTS

    def on_event(self, event) -> None:
        """On the link's thread, and before the reading that shows it."""
        if event.code == "boot" or event.latch in LOST_POWER:
            self._happened += 1

    def on_link_state(self, state) -> None:
        """On the link's thread. ``connecting`` is no loss: the arm link shakes hands anew after each answer it did not get, and what
        may have happened meanwhile the board's clock and its number say (``on_sample``)."""
        if state.follower not in ("ok", "connecting"):
            self._happened += 1

    @staticmethod
    def _silent_s(before, sample) -> float:
        """How long the board had no whole reading, by its own clock: readings that come late come close together."""
        if sample.boot_id == before.boot_id:
            return sample.board_s - before.board_s
        return sample.arrival_s - before.arrival_s

    def tick(self) -> None:
        since, now = self._generation(), time.monotonic()
        by_itself = self.by_itself and self._left > 0
        if now < self._next or not (by_itself or self._by_the_look) or not self._held() or self._readings.learns:
            return
        if not self._asking.acquire(blocking=False):             # a torque-on is on its way: this comes back in a moment
            return
        try:
            if by_itself:
                self._switch_on(since, now)
            else:                                # a student was refused: perhaps the joint is turned back by now
                self._look_again(now)
        finally:
            self._asking.release()

    def _look_again(self, now: float) -> None:
        reading = self._readings.now(AGE_S)
        if self._by_the_look:                    # else a press was refused for something else since the tick began
            self._next = now + LOOK_AGAIN_S
            refusal = self._refusal(reading)
            self._stands(refusal, by_the_look=refusal is not None)

    def _switch_on(self, since: int, now: float) -> None:
        reading = self._readings.now(AGE_S)
        if self.has_power(reading):
            self.by_itself = False               # held since the environment before this one: it stays held
            self._stiff()
        elif reading is None or not reading.latches & LEFT_ALONE:
            left, self._left = self._left - 1, 0
            answer, asked = self._try(since, now + BEFORE_S)
            if answer.ok:
                self._stiff()
            elif not asked:
                self._left, self._next = max(left + 1, self._left), time.monotonic() + LOOK_AGAIN_S
            elif answer.code in MAY_PASS:        # and the probe may have healed meanwhile
                self._left, self._next = max(left, self._left), time.monotonic() + RETRY_S
