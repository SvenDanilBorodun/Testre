# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What the arm bridge needs of an arm link (spec C, C4-09; the seam is SPEC-B §8.3, §8.9). ``link_adapter`` serves it over
spec B's client, ``native/tests/tools/fake_link.py`` for the tests; ``test_arm_bridge_link.py`` holds both to one contract.

Radians, seconds and spec B's names throughout; joints in follower order ``joint1`` to ``joint5``, ``RL_joint``. ``*_s`` that
is a moment is the engine's ``time.monotonic()``, which the arm link's process shares.

``heartbeat`` and ``setpoint`` never wait and never raise; ``False``: the arm link is gone. Every other call waits for its
answer, 2.0 s at most (``REQUEST_S``, then ``busy``), a PREPARE ``PREPARE_S``. The callbacks come on one thread of the link's, in order; the
answers come on it as well, so a callback that waits for one, or for whoever waits for one, stops everything.

``busy`` is no „no“: the answer was lost or is late, and the board may have done it (SPEC-B §8.12). What came of it the next
reading says, never the answer.

**Whoever asks for power, a motion or a cleared latch names ``stops``, the board's count of its own stops, out of the reading he
judged** (appendix protocol §2). Has the board stopped or started since, it does nothing and answers ``STOPPED_SINCE``: a „no“ whose
reason comes with the next event or reading. So nobody asks without it, and ``None`` is for the one mode that stops, ``hold``."""

from __future__ import annotations

from typing import Callable, NamedTuple, Optional, Protocol

from edubotics_proc.board_finding import Finding

REQUEST_S = 2.0
PREPARE_S = 9.0                  # a PREPARE asks every servo of the leader ten questions and then reads it twenty times
STOPPED_SINCE = "stopped_since"

# ``Sample.state``: the board is on its way, whoever sent it there.
ON_A_PATH = frozenset({"moving", "stopping"})
MOVING = ON_A_PATH | {"teleop", "setpoint"}


class Answer(NamedTuple):
    """What a request came to: spec B's code and its German sentence. ``overtaken``: ``ok``, but a newer motion command came
    first and nothing of this one ran."""

    ok: bool
    code: str = "ok"
    sentence_de: str = ""
    overtaken: bool = False


class Sample(NamedTuple):
    """One reading of all six servos; one that missed a servo never comes."""

    arrival_s: float
    board_s: float                   # the board's own clock, which begins anew with every ``boot_id``
    boot_id: int
    state: str                       # the kernel's: ``limp``, ``hold``, ``moving``, ``setpoint``, ``provision_fault`` …
    torqued: bool                    # every servo is under power, by what the board switched on and has not let go of
    powered: Optional[bool]          # some servo is, by what the servos say; ``None``: nobody has read it (``servo_torque``)
    whole: bool                      # every servo is, by what the board switched on or by what all six say
    beaten: bool                     # the board had a heartbeat within the last second, by its own clock
    latches: frozenset               # what holds the arm until somebody clears it, by ``clear_latch``'s keys
    position: tuple
    velocity: tuple
    load: tuple
    stops: int                       # how often the board has stopped, counted from a number of each start's own; it only differs
    measured_s: float = float("-inf")    # when it was true, on this PC's clock (``readings.BoardTime``); -inf: nobody knows
    goal: Optional[tuple] = None     # what each servo is told at this moment, as the board says it; of a limp arm where it is


class Event(NamedTuple):
    """``sentence_de`` is empty for a code spec B never shows; ``latch`` is the key of the latch the event reports."""

    code: str
    sentence_de: str = ""
    latch: Optional[str] = None


class LinkState(NamedTuple):
    """``absent``, ``connecting``, ``ok`` or ``lost`` for each arm; ``code`` says why, of whichever is not well."""

    follower: str
    leader: str
    code: str
    sentence_de: str = ""


class LeaderReading(NamedTuple):
    """One reading of the leader's six servos, in the follower's joints and before any clamp. It was true at some moment between
    ``asked_s`` and ``answered_s``. They come while the teleoperation is prepared or on."""

    asked_s: float
    answered_s: float
    whole: bool                      # every servo answered; the value of one that did not is NaN
    position: tuple


class Teleop(NamedTuple):
    """``off``, ``prepared``, ``on`` (the arm follows the leader) or ``lost``; ``code`` is spec B's reason for ``lost``, and its
    sentence, which is empty where it needs more than the code: the event of the same code has it then."""

    state: str
    code: str
    sentence_de: str = ""


class Prepared(NamedTuple):
    """What a PREPARE found. ``leader`` and ``speed`` are there when ``answer`` is ``ok``."""

    answer: Answer
    leader: Optional[tuple] = None   # where it stands, in the follower's joints and before any clamp
    speed: Optional[tuple] = None    # of each joint, rad/s


class ArmLink(Protocol):
    on_sample: Optional[Callable[[Sample], None]]
    on_event: Optional[Callable[[Event], None]]
    on_link_state: Optional[Callable[[LinkState], None]]
    on_leader: Optional[Callable[[LeaderReading], None]]
    on_teleop_state: Optional[Callable[[Teleop], None]]

    def connect(self, timeout_s: float) -> Answer: ...
    def heartbeat(self, sensor_age_s: float) -> bool: ...
    def setpoint(self, position, velocity=None, span_s: float = 0.0) -> bool: ...
    def trajectory(self, joint_names, points, purpose: str, stops: int) -> Answer: ...       # points: [(seconds, positions), …]
    def stop_on_path(self) -> Answer: ...                                       # it overtakes what was asked for before it
    def mode(self, name: str, stops: Optional[int]) -> Answer: ...              # ``setpoint``, or ``hold`` with ``None``
    def energise(self, stops: int, unless) -> Answer: ...                       # ``unless()``: asked as it gets its place before a later „off“
    def torque_off(self) -> Answer: ...
    def teleop_prepare(self) -> Prepared: ...                                   # reads the leader, up to ``PREPARE_S``; moves nothing
    def teleop_on(self, stops: int) -> Answer: ...                              # ``ok``: the arm follows, and ``on_teleop_state`` said so
    def teleop_off(self) -> Answer: ...                                         # it overtakes, as ``torque_off``; the arm holds
    def clear_latch(self, keys, stops: int) -> Answer: ...
    def finding(self) -> Optional[Finding]: ...                                 # the board's, when this session began
    def latch_sentence(self, latch: str) -> str: ...                            # when its event did not say it
    def stopped_sentence(self) -> str: ...                                      # when nobody said why it has stopped
    def partial_samples(self) -> int: ...                                       # readings that missed a servo, so far
    def heard_at(self) -> float: ...                                            # when the board said anything at all
