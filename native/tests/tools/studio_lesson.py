# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A lesson in Roboter Studio at a V1 with its camera tower and nothing else (spec C, C6-01).

Everything between the page's request and the servos' registers is the product: the robot tier in a process of its own, spec B's
client, arm link and firmware core (``board_rig``), the camera ingest and the tag detector. What stands in is outside of it: the
servos, the pictures, and the cubes. ``Mat`` has those: they lie where the camera sees them, and the claw stops at one it closes
on, so „hält“ is read off the servo as on a real arm. The arm is the nominal V1 and the calibration that of a perfect arm check,
so where the claw is follows from the servos alone.

``Lesson.goals`` reads what the board told the servos, off the bus. ``Lesson.page`` asks with the page's own fields and gives a
request the page's own time (``useRosServiceCaller.js``)."""

from __future__ import annotations

import contextlib
import json
import math
from pathlib import Path
import random
import sys
import time

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1])]
import kit_tier  # noqa: E402
from board_rig import Board  # noqa: E402
from edubotics_boardproto import arm_spec_gen as spec  # noqa: E402
from edubotics_boardproto import convert  # noqa: E402
from edubotics_proc import kit_calib  # noqa: E402
from edubotics_station import ports  # noqa: E402
from goals import Goals  # noqa: E402
from physical_ai_server.workflow import object_catalog, scene_fixture  # noqa: E402
from physical_ai_server.workflow.autocal import chain, store  # noqa: E402
from test_robot_tier_boot import tier_environment  # noqa: E402

HOME = [0.0, 0.64, 0.64, 0.0, 0.0, 0.9]
CLAW = 5                                     # the joint
CUBE = object_catalog.fixed_catalog("v1_studio").recipe_for_type("wuerfel")
ON_THE_CUBE_RAD = CUBE.gripper_close_rad + 0.25      # where the claw meets it: more than the margin „hält“ asks for
ENDS = ("finished", "error", "stopped")
HANGS = 20.0                                 # ticks of the elbow in the Grundstellung: a sound V1 is expected at 18 to 24
A_CYCLE_RAD = 0.03                           # 0.6 of the V1's 4.72 rad/s in 10 ms: no motion of the node's is quicker
JOG = {"mode": "joint", "index": 0, "delta": 0.0, "target_x": 0.0, "target_y": 0.0, "target_z": 0.0, "duration_s": 0.0}


class Mat:
    """The cubes, by their tag: ``{tag: (x, y)}``."""

    hangs = 0.0                              # as ``feetech_sim`` has it, of the lesson's arm

    def __init__(self, arm, cubes: dict) -> None:
        self._arm, self.cubes, self.held = arm, dict(cubes), None
        self.story: list = []                # („takes“ or „puts“, tag, where the claw was)
        self.told: list = []                 # what the servos were told at each of them
        self._claw = arm.servos[CLAW]
        self._moves = self._claw.step
        self._claw.step = self._step
        self._pictures: dict = {}

    def pose(self) -> list:
        return [convert.tick_to_rad(servo.present(), sign) for servo, sign in zip(self._arm.servos, convert.JOINT_SIGNS)]

    def claw(self, joints=None) -> tuple:
        """Where its tip is, above the table's plane; or would be."""
        x, y, z = chain.ee("v1", (joints or self.pose())[:CLAW])[:3, 3]
        return float(x), float(y), float(z) + scene_fixture.LIFT_M

    def hanging(self, told) -> list:
        """The pose an arm with this one's weight comes to rest in when it is told ``told``."""
        from edubotics_devboard import feetech_sim

        gives = self.hangs * spec.RAD_PER_TICK / abs(feetech_sim.v1_gravity(HOME[:CLAW])[1])
        pose = list(told)
        for _ in range(10):                  # what it weighs there, and not where it was told to be
            pull = feetech_sim.v1_gravity(pose[:CLAW])
            pose = [goal + gives * pull[joint - 1] if joint in (1, 2, 3) else goal for joint, goal in enumerate(told)]
        return pose

    def _notes(self, what: str, tag: int, where: tuple) -> None:
        self.story.append((what, tag, where))
        self.told.append([convert.tick_to_rad(servo.goal(), sign) for servo, sign in zip(self._arm.servos, convert.JOINT_SIGNS)])

    def _opening(self) -> float:
        return convert.tick_to_rad(self._claw.present(), convert.JOINT_SIGNS[CLAW])

    def _step(self, dt: float = 0.001) -> bool:
        """One millisecond of the claw's servo, on the board's thread."""
        before, moved, now = self._opening(), self._moves(dt), self._opening()
        if self.held is None and before >= ON_THE_CUBE_RAD > now:
            x, y, z = self.claw()
            self.held = next((tag for tag, at in self.cubes.items() if math.dist(at, (x, y)) < 0.01 and z < CUBE.object_height_m), None)
            if self.held is not None:
                self._notes("takes", self.held, (x, y, z))
        elif self.held is not None and now > ON_THE_CUBE_RAD + 0.02:
            x, y, z = self.claw()
            self.cubes[self.held] = (x, y)
            self._notes("puts", self.held, (x, y, z))
            self.held = None
        if self.held is not None and self._opening() < ON_THE_CUBE_RAD:
            self._claw.p += convert.rad_to_tick(ON_THE_CUBE_RAD, convert.JOINT_SIGNS[CLAW]) - self._claw.reading()
            self._claw.w = 0.0
        return moved

    def shows(self, look: int) -> tuple:
        """What the tower's camera sees; a cube in the claw is hidden under it."""
        lies = tuple(sorted((tag, at) for tag, at in dict(self.cubes).items() if tag != self.held))
        key = lies, look % kit_tier.LOOKS
        if key not in self._pictures:
            if self._pictures and next(iter(self._pictures))[0] != lies:
                self._pictures.clear()
            self._pictures[key] = kit_tier.with_cubes(lies, CUBE.object_height_m, look % kit_tier.LOOKS)
        return self._pictures[key]


class Lesson:
    """``with Lesson(tmp_path, {20: (0.20, 0.05)}) as lesson``: the environment is up and its calibration checked; the student has not
    pressed „Roboter aktivieren“ yet. ``texts``: ``text_programs.broker`` of the lesson's Python and Java. ``leader``: where the leader
    stands, ``when -> the six joints`` or the six; ``lesson.hand`` is it from then on. ``None``: the kit has none. The arm hangs under its
    weight, and its kit was measured on that very arm (``weigh_the_kit.py``); ``hangs=0.0``: neither. ``measured=False``: nobody has
    measured it yet."""

    def __init__(self, folder: Path, cubes=None, *, pose=(0.1, 0.95, 1.05, -0.4, 0.1, 0.6), texts=None,
                 leader=None, hangs: float = HANGS, measured: bool = True) -> None:
        self._hangs, self._measured = hangs, measured
        self._folder, self._cubes, self._pose, self._texts = folder, cubes or {}, pose, texts or contextlib.nullcontext()
        self.hand = leader
        self._names = iter(range(1, 1000))

    def __enter__(self) -> "Lesson":
        (self._folder / "kit" / "calib").mkdir(parents=True)
        own = kit_calib.ensure_own_folder(self._folder / "kit", ports.user_sid(), False)
        self.calibration = store.Store(str(own))
        if self._measured:
            self.calibration.write(kit_tier.a_weighed_arm_check() if self._hangs else kit_tier.an_arm_check())
        with contextlib.ExitStack() as undone:
            self.board = Board(self._pose, leader=self.hand is not None, hangs=self._hangs)
            if self.hand is not None:
                self._holds_the_leader()
            undone.callback(self.board.close)
            self.mat = Mat(self.board.arm, self._cubes)
            self.mat.hangs = self._hangs
            self.goals = Goals(self.board.arm, self.board.port.lock)
            texts = undone.enter_context(self._texts)
            self.page = undone.enter_context(kit_tier.KitTier(tier_environment(
                self._folder, EDUBOTICS_CALIB_DIR=str(own), EDUBOTICS_SCENE_CAMERA_PROFILE="tower_v1",
                **(texts.environment if texts else {})), arm_link=self.board.connection))
            if texts:
                self.page.inside(texts.begins)
                undone.callback(self.page.inside, texts.ends)
            self.page.camera.shows = self.mat.shows
            self.page.sees()
            if self._measured:
                said = self.page.call("/calibration/start", step="mat_check")
                assert said["success"], said
            self._undone = undone.pop_all()
        return self

    def __exit__(self, *exc) -> None:
        self._undone.__exit__(*exc)

    def _holds_the_leader(self) -> None:
        def stands(joint: int) -> float:
            pose = self.hand(time.monotonic()) if callable(self.hand) else self.hand
            return 2048 + pose[joint] * convert.JOINT_SIGNS[joint] * 2048 / math.pi
        for joint, servo in enumerate(self.board.leader.servos):
            servo.reading = lambda joint=joint: stands(joint)

    # ── the arm ────────────────────────────────────────────────────────────
    def pose(self) -> list:
        with self.board.held():
            return self.mat.pose()

    def claw(self) -> tuple:
        with self.board.held():
            return self.mat.claw()

    def told(self) -> list:
        """Where the arm was told to be, and it is: no further below it than its weight explains."""
        time.sleep(0.3)                      # it hangs as soon as it stands
        told, at = self.goals.standing(), self.pose()
        assert all(abs(goal - here) < 0.05 for goal, here in list(zip(told, at))[:CLAW]), (told, at)
        return told

    def kernel(self) -> dict:
        """The board's own view. It lives on when nobody reads from it any more."""
        with self.board.held():
            self.board.port._run_due()
            return self.board.softboard.view()

    def by_hand(self, target, seconds: float = 1.5) -> None:
        """The student leads the limp arm there; where nobody lets it go, it does not give."""
        servos, begun = self.board.arm.servos, time.monotonic()
        with self.board.held():
            assert not any(servo.reg[40] for servo in servos), "it is stiff"
            begins = [servo.reading() for servo in servos]
        ends = [convert.rad_to_tick(angle, sign) for angle, sign in zip(target, convert.JOINT_SIGNS)]
        gone = 0.0
        while gone < 1.0:
            before, gone = gone, min(1.0, (time.monotonic() - begun) / seconds)
            with self.board.held():
                for servo, begin, end in zip(servos, begins, ends):
                    self.board.arm.move_by(servo.id, (end - begin) * (_eased(gone) - _eased(before)))
            time.sleep(0.01)

    def stands(self, for_s: float = 1.2) -> bool:
        since = self.goals.now()
        time.sleep(for_s)
        return self.goals.moves(since) == []

    # ── the page's buttons ─────────────────────────────────────────────────
    def presses_leader(self, ask: str, within_s: float = 60.0) -> dict:
        """„Leader verbinden“ (``enable``), „Leader abschalten“ (``disable``), „Leader prüfen“ (``check``), as the station hands it on."""
        return self.leader_answers(self.asks_leader(ask), within_s)

    def asks_leader(self, ask: str) -> str:
        """The press alone: „Stopp“ comes while „Leader verbinden“ is under way."""
        number = f"{ask} {next(self._names)}"
        self.page.parent.send("leader", id=number, ask=ask)
        return number

    def leader_answers(self, number: str, within_s: float = 60.0) -> dict:
        return self.page.until(lambda: [said for said in self.page.said("leader_answer") if said["id"] == number], within_s)[0]

    def activates(self) -> None:
        said = self.page.call("/edubotics/activate")
        assert said["success"], said
        self.page.state("active", 30.0)

    def starts(self, *program, **payload) -> str:
        """„Start“; the run's name. ``program``: blocks, or ``language`` and ``files`` in ``payload``."""
        name, said = self.tries_to_start(*program, **payload)
        assert said["success"], (said, self.page.tells())
        return name

    def tries_to_start(self, *program, **payload) -> tuple:
        name = f"program {next(self._names)}"
        blocks = [stack(*program)] if program else [{"type": "edubotics_code_program_v1", "id": "code"}]
        whole = {"blocks": {"languageVersion": 0, "blocks": blocks}, "variables": [], "zones": [], "tempo": 1, "trajectories": {},
                 "destinations": [], **payload}
        return name, self.page.answered(self.page.ask("/workflow/start", workflow_json=json.dumps(whole), workflow_id=name), 30.0)

    def said_of(self, name: str) -> list:
        return [said for said in self.page.heard.get("/workflow/status", []) if said["workflow_id"] == name]

    def end_of(self, name: str, within_s: float = 120.0) -> tuple:
        """``(phase, why)`` of the program's last word."""
        end = time.monotonic() + within_s
        while not any(said["phase"] in ENDS for said in self.said_of(name)):
            assert time.monotonic() < end and self.page.is_there(), self.tells(name)
            time.sleep(0.01)
        time.sleep(0.2)                      # the reason follows the end in a status of its own
        said = self.said_of(name)
        assert sum(status["phase"] in ENDS for status in said) == 1, said
        return (next(status["phase"] for status in said if status["phase"] in ENDS),
                " / ".join(dict.fromkeys(status["error"] for status in said if status["error"])))

    def lines_of(self, name: str) -> list:
        """The Protokoll of the run on the page. The program's own lines carry no name."""
        every = self.page.heard.get("/workflow/status", [])
        first = next(number for number, said in enumerate(every) if said["workflow_id"] == name)
        return [said["log_message"] for said in every[first:] if said["workflow_id"] in ("", name) and said["log_message"]]

    def tells(self, name: str) -> str:
        return "\n".join([f"{name} does not end; the arm stands at {[round(q, 3) for q in self.pose()]}", *self.lines_of(name)[-20:],
                          *self.page.log[-20:]])

    def stops(self) -> dict:
        return self.page.call("/workflow/stop")

    def jogs(self, **how) -> dict:
        return self.page.answered(self.asks_for_a_jog(**how), 45.0)

    def asks_for_a_jog(self, **how) -> str:
        return self.page.ask("/workshop/jog", **{**JOG, **how})

    def guides(self, on: bool) -> dict:
        """„Arm freischalten“, and „Arm festsetzen“, which is also „Stopp“ of whatever is moved by hand."""
        return self.page.call("/workshop/hand_guide", enabled=on)

    def records(self, action: str) -> dict:
        return self.page.call("/workshop/record", action=action)

    def plays(self, points_json: str, speed: float = 1.0) -> dict:
        return self.page.answered(self.page.ask("/workshop/replay", name="", points_json=points_json, speed=speed), 60.0)

    def captures(self, name: str) -> dict:
        return self.page.call("/workshop/capture_pose", name=name)


def in_a_hand(pose, rad_s: float, seed: int):
    """A leader somebody holds at ``pose``: every joint goes slowly to and fro, with ``rad_s`` on average (rms), and trembles a little.
    Nobody has measured a real hand yet (bench X12)."""
    dice = random.Random(seed)

    def wave(speed: float, slowest: float, quickest: float) -> tuple:
        turns = 2 * math.pi * dice.uniform(slowest, quickest)
        return speed * math.sqrt(2) / turns, turns, dice.uniform(0, 2 * math.pi)
    joints = [[*(wave(rad_s / 2, 0.15, 1.5) for _ in range(4)), wave(0.1, 8.0, 11.0)] for _ in pose]
    return lambda now: [q + sum(far * math.sin(turns * now + begins) for far, turns, begins in waves) for q, waves in zip(pose, joints)]


def _eased(part: float) -> float:
    return part * part * (3 - 2 * part)


# ── programs, as the page sends them ─────────────────────────────────────────────────────────────────────────

def stack(*blocks) -> dict:
    """One after the other, each with an id."""
    whole = None
    for number, block in reversed(list(enumerate(blocks))):
        whole = {"id": f"b{number}", **block, **({"next": {"block": whole}} if whole else {})}
    return whole


def pin(name: str, x: float, y: float) -> dict:
    return {"type": "edubotics_destination_pin", "fields": {"NAME": name, "X": str(x), "Y": str(y), "Z": "0.0"}}


def to(name: str, block: str = "edubotics_move_to") -> dict:
    return {"type": block, "inputs": {"DESTINATION": {"block": {"type": "edubotics_destination_ref", "fields": {"NAME": name}}}}}


def drop(name: str) -> dict:
    return to(name, "edubotics_drop_at")


def grasp(kind: str = "wuerfel") -> dict:
    return {"type": "edubotics_grasp_object", "fields": {"OBJECT_TYPE": kind}}


def replay(name: str) -> dict:
    return {"type": "edubotics_replay_trajectory", "fields": {"NAME": name, "SPEED": 1}}


def repeat(times: int, *blocks) -> dict:
    return {"type": "controls_repeat_ext", "inputs": {"TIMES": {"block": {"type": "math_number", "fields": {"NUM": times}}},
                                                      "DO": {"block": stack(*({"id": f"r{n}", **block} for n, block in enumerate(blocks)))}}}


GO_HOME = {"type": "edubotics_home"}
