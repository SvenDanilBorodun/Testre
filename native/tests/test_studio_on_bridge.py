# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Roboter Studio on the V1 of the native app (spec C, C6-01): a student's programs in blocks, Python and Java on the real robot tier,
spec B's arm link and board (``studio_lesson``): they see a cube, take it and put it where the program says, one after the other.
Then what ends one, „Stopp“ and the board, and that the next one runs.

What the arm did is read off the servos and off the cube, never off what a program says of itself."""

from __future__ import annotations

import math
from pathlib import Path
import random
import sys
import time

import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE / "tools"), str(HERE)]
import family  # noqa: E402
import studio_lesson as studio  # noqa: E402
import text_programs  # noqa: E402
from edubotics_boardproto import texts_de  # noqa: E402
from edubotics_robot import texts_de as ours  # noqa: E402
from studio_lesson import A_CYCLE_RAD, GO_HOME, HOME, Lesson, drop, grasp, pin, repeat, to  # noqa: E402

pytestmark = pytest.mark.stack
LEFT, RIGHT = (0.20, 0.08), (0.22, -0.08)
PYTHON = """import robot

robot.pin("Ablage", {x}, {y}, 0.0)
robot.home()
robot.grasp("wuerfel")
print("hält:", robot.is_holding())
robot.drop_at("Ablage")
robot.home()
"""
JAVA = """import edubotics.Robot;

public class Main {{
    public static void main(String[] args) {{
        Robot.pin("Ablage", {x}, {y}, 0.0);
        Robot.home();
        Robot.grasp("wuerfel");
        System.out.println("hält: " + (Robot.isHolding() ? "True" : "False"));
        Robot.dropAt("Ablage");
        Robot.home();
    }}
}}
"""
# It goes to and fro until somebody ends it.
PYTHON_MOVES = """import robot

robot.pin("Links", 0.20, 0.10, 0.0)
robot.pin("Rechts", 0.20, -0.10, 0.0)
while True:
    robot.move_to("Links")
    robot.move_to("Rechts")
"""
JAVA_MOVES = """import edubotics.Robot;

public class Main {
    public static void main(String[] args) {
        Robot.pin("Links", 0.20, 0.10, 0.0);
        Robot.pin("Rechts", 0.20, -0.10, 0.0);
        while (true) {
            Robot.moveTo("Links");
            Robot.moveTo("Rechts");
        }
    }
}
"""
LANGUAGES = ["blocks", "python", pytest.param("java", marks=text_programs.needs_java)]


@pytest.fixture(autouse=True)
def nobody_is_left(tmp_path):
    yield
    family.nobody_is_left(tmp_path)


@pytest.fixture
def lesson(tmp_path):
    with Lesson(tmp_path, {20: (0.20, 0.0)}, texts=text_programs.broker(tmp_path / "sandbox")) as made:
        made.activates()
        yield made


def takes_the_cube_to(lesson, language: str, place) -> str:
    if language == "blocks":
        return lesson.starts(pin("Ablage", *place), GO_HOME, grasp(), drop("Ablage"), GO_HOME)
    text = (PYTHON if language == "python" else JAVA).format(x=place[0], y=place[1])
    return lesson.starts(language=language, files={"main.py" if language == "python" else "Main.java": text})


def moves_on(lesson, language: str) -> str:
    """A program that moves until somebody ends it."""
    if language == "blocks":
        return lesson.starts(pin("Links", 0.20, 0.10), pin("Rechts", 0.20, -0.10), repeat(50, to("Links"), to("Rechts")))
    return lesson.starts(language=language, files={"main.py": PYTHON_MOVES} if language == "python" else {"Main.java": JAVA_MOVES})


def moving(lesson) -> None:
    since = lesson.goals.now()
    lesson.page.until(lambda: lesson.goals.moves(since), 60.0)


def lies_at(lesson, place) -> None:
    """The program tells the arm the place, and nothing corrects where it hangs there: so the cube lies beside it by what the weight does at
    that very place, 7 to 11 mm for an elbow that hangs 20 ticks in the Grundstellung."""
    what, tag, (x, y, z) = lesson.mat.story[-1]
    assert (what, tag, lesson.mat.held) == ("puts", 20, None)
    told, hangs = lesson.mat.claw(lesson.mat.told[-1]), lesson.mat.claw(lesson.mat.hanging(lesson.mat.told[-1]))
    assert math.dist(told[:2], place) < 0.003 and told[2] < 0.06, "where the program says, and let go of above the table"
    assert math.dist((x, y), hangs[:2]) < 0.002 and abs(z - hangs[2]) < 0.003, (told, hangs, (x, y, z))


# ── the ordinary way ──────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("language", LANGUAGES)
def test_a_program_takes_the_cube_where_it_lies_and_puts_it_where_it_says_again_and_again(lesson, language):
    for number, place in enumerate((RIGHT, LEFT)):
        since = lesson.goals.now()
        name = takes_the_cube_to(lesson, language, place)
        assert lesson.end_of(name) == ("finished", ""), lesson.tells(name)
        lies_at(lesson, place)
        assert [what for what, *_ in lesson.mat.story] == ["takes", "puts"] * (number + 1)
        assert lesson.told() == pytest.approx(HOME, abs=0.005)
        assert lesson.goals.largest_step(since) < A_CYCLE_RAD
        if language != "blocks":
            assert "hält: True" in " ".join(lesson.lines_of(name))
    assert lesson.page.notices() == []


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_pc_that_stands_still_again_and_again_costs_a_program_nothing(lesson, language):
    """FAILS FIRST (27 December, GitHub's slow Windows): the engine gets no processor for 0.6 s, at any moment of the program. No message
    ends on the way, so there is no place where the arm would have to wait for the next one."""
    lesson.page.inside("listens()")
    since, moment = lesson.goals.now(), random.Random(language)
    name, stood = takes_the_cube_to(lesson, language, RIGHT), 0
    while not any(said["phase"] in studio.ENDS for said in lesson.said_of(name)):
        time.sleep(moment.uniform(0.2, 1.6))
        with family.standing_still(lesson.page.process.pid):
            time.sleep(0.6)
        stood += 1
    assert lesson.end_of(name) == ("finished", ""), lesson.tells(name)
    lies_at(lesson, RIGHT)
    assert stood > 8 and lesson.goals.largest_step(since) < A_CYCLE_RAD and lesson.page.notices() == []
    ends = [max(abs(b - a) for a, b in zip(points[-2][1], points[-1][1])) / (points[-1][0] - points[-2][0])
            for _, points in lesson.page.inside("_said")]
    assert len(ends) > 6 and max(ends) < 0.1, "every message ends at rest"


def test_the_arm_link_is_asked_for_exactly_what_the_node_sent_and_for_nothing_else(lesson):
    lesson.page.inside("listens()")
    assert lesson.end_of(takes_the_cube_to(lesson, "blocks", RIGHT)) == ("finished", "")
    said, asked = lesson.page.inside("[_said, _asked]")         # no torque-on: the arm is held (``test_held_arm.py``)
    assert [what for what, *_ in asked] == ["trajectory"] * len(said) and len(said) > 6
    assert [[names, [[at, list(row)] for at, row in points]] for _, names, points, *_ in asked] == said
    assert {purpose for *_, purpose, _ in asked} == {"program"}


# ── „Stopp“ ───────────────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("language", LANGUAGES)
def test_stopp_ends_a_program_in_the_middle_of_a_movement_and_the_next_one_runs(lesson, language):
    for _ in range(2):
        name = moves_on(lesson, language)
        moving(lesson)
        time.sleep(0.5)
        since, asked = lesson.goals.now(), lesson.board.arm.clock.now_us / 1e6
        assert lesson.stops()["success"]
        assert lesson.stands()
        moved = lesson.goals.moves(since)
        assert not moved or moved[-1] - asked < 1.0, "it stops, and does not finish its way"
        assert lesson.goals.largest_step(since) < A_CYCLE_RAD
        assert lesson.end_of(name) == ("stopped", "")
    assert lesson.end_of(takes_the_cube_to(lesson, language, LEFT)) == ("finished", "")
    lies_at(lesson, LEFT)
    assert lesson.page.notices() == []


# ── the board ends it ─────────────────────────────────────────────────────────────────────────────────────────

def presses_the_key(lesson) -> None:
    for down in (True, False):
        lesson.board.press_the_key(down)
        time.sleep(0.2)


ENDS_IT = {
    "the STOP key": (presses_the_key, texts_de.sentence("stop_key")),
    "a restart of the board": (lambda lesson: lesson.board.restart(), ours.ARM_BOARD_RESTARTED_DE)}


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_board_abort_fails_the_program_in_german(lesson, language):
    """One end, one sentence, the same in every place; nothing moves until the activation; then the same student goes on."""
    for (how, (ends_it, sentence_de)), place in zip(ENDS_IT.items(), (RIGHT, LEFT), strict=True):
        told = len(lesson.page.notices())
        name = moves_on(lesson, language)
        moving(lesson)
        time.sleep(0.5)
        since = lesson.goals.now()
        ends_it(lesson)
        assert lesson.end_of(name, 20.0) == ("error", ours.plain(sentence_de)), how
        assert lesson.stands() and lesson.goals.largest_step(since) < A_CYCLE_RAD
        assert lesson.page.notices()[told:] == [sentence_de] and lesson.page.state("failed")["message"] == sentence_de
        assert lesson.kernel()["torque_mask"] == 0x3F, "it holds, as the sentence says"

        since = lesson.goals.now()
        name = takes_the_cube_to(lesson, language, place)
        assert lesson.end_of(name, 20.0) == ("error", ours.plain(sentence_de)), "nothing moves before the activation"
        assert lesson.goals.moves(since) == []

        lesson.activates()
        name = takes_the_cube_to(lesson, language, place)
        assert lesson.end_of(name) == ("finished", ""), lesson.tells(name)
        lies_at(lesson, place)
