# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""No camera ever takes another one's role (spec C, C4-10b (a), acceptance 4 and 4b; ``edubotics_capture.roles``).

``fake_pc.PC`` gives a camera the link Windows would: from its socket, when it has no serial number. The walk moves cameras
between sockets at random for thousands of steps and holds one rule after each: a role whose camera is known has the camera
the student chose for it, by the camera itself, which only the simulation knows.
"""

from __future__ import annotations

from pathlib import Path
import random
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
from fake_pc import PC, TOWER_KIND, WRIST_KIND, Camera  # noqa: E402
from edubotics_capture import mf_devices, roles  # noqa: E402  (fake_pc put native/capture on the path)

pytestmark = pytest.mark.depsfree


def given(**cameras) -> list:
    return [{"role": role, "path": camera.link(), "name": mf_devices.title(mf_devices.Device(
        camera.link(), camera.kind[2], 0, f"Port_#{camera.socket:04}.Hub_#0001"))} for role, camera in cameras.items()]


class Lesson:
    """The roles a student gave, the PC, and a clock."""

    def __init__(self, pc: PC, **cameras) -> None:
        self.pc, self.cameras, self.now = pc, cameras, 0.0
        self.roles = roles.Roles()
        self.roles.assign(given(**cameras), pc.plugged(), self.now)
        self.said: list = []

    def later(self, seconds: float) -> "Lesson":
        end = self.now + seconds
        while self.now < end:
            self.now += 0.5
            self.said += self.roles.look(self.pc.plugged(), self.now)
        return self

    def of(self, role: str):
        """The state of a role, and the name of the camera its link leads to."""
        state, link = self.roles.of(role)
        there = next((camera.name for camera in self.pc.cameras if camera.link() == link), None)
        return state, there if state == roles.HERE else None


def test_a_camera_that_is_pulled_and_comes_back_is_the_same_one():
    tower, wrist = Camera("tower"), Camera("wrist", WRIST_KIND)
    pc = PC(tower, wrist)
    lesson = Lesson(pc, scene=tower, gripper=wrist)
    assert lesson.of("scene") == (roles.HERE, "tower") and lesson.of("gripper") == (roles.HERE, "wrist")
    pc.pull(tower)
    lesson.later(1.0)
    assert lesson.of("scene") == (roles.LOST, None) and lesson.of("gripper") == (roles.HERE, "wrist")
    pc.plug(tower, 1)
    lesson.later(1.0)
    assert lesson.of("scene") == (roles.HERE, "tower") and lesson.said == []


def test_a_camera_in_another_socket_takes_its_role_with_it():
    """Acceptance 4b: a new link, the one camera of that kind that came, 2.0 s later; the kit is told the new link once."""
    tower, wrist = Camera("tower"), Camera("wrist", WRIST_KIND)
    pc = PC(tower, wrist)
    lesson = Lesson(pc, scene=tower, gripper=wrist)
    before = tower.link()
    pc.pull(tower)
    lesson.later(0.5)
    pc.plug(tower, 3)
    lesson.later(1.0)
    assert lesson.of("scene") == (roles.LOST, None), "it may be put back where it was"
    lesson.later(1.5)
    assert lesson.of("scene") == (roles.HERE, "tower")
    assert lesson.said == [roles.Moved("scene", before, tower.link(), "Innomaker-U20CAM-1080P (USB-Anschluss 3, Hub 1)")]
    lesson.later(5.0)
    assert len(lesson.said) == 1


def test_a_camera_that_was_moved_between_two_lessons_is_found_too():
    tower = Camera("tower")
    pc = PC(tower)
    chosen = given(scene=tower)
    pc.pull(tower)
    pc.plug(tower, 4)
    lesson = Lesson(pc, scene=tower)
    lesson.roles.assign(chosen, pc.plugged(), 0.0)
    assert lesson.of("scene") == (roles.ABSENT, None)
    assert lesson.later(2.0).of("scene") == (roles.HERE, "tower")


def test_a_spare_of_the_kind_that_is_there_alone_at_the_start_is_taken_for_the_missing_one():
    """Accepted: it cannot be told from the case above. The student reads that the role moved."""
    tower, spare = Camera("tower"), Camera("spare")
    pc = PC(tower)
    chosen = given(scene=tower)
    pc.pull(tower)
    pc.plug(spare, 4)
    lesson = Lesson(pc)
    lesson.roles.assign(chosen, pc.plugged(), 0.0)
    assert lesson.later(2.0).of("scene") == (roles.HERE, "spare") and isinstance(lesson.said[0], roles.Moved)


def test_a_camera_that_is_not_plugged_in_is_absent_and_no_other_kind_takes_its_place():
    tower, wrist = Camera("tower"), Camera("wrist", WRIST_KIND)
    pc = PC(tower)
    chosen = given(scene=tower)
    pc.pull(tower)
    pc.plug(wrist, 1)                            # in the very same socket
    lesson = Lesson(pc)
    lesson.roles.assign(chosen, pc.plugged(), 0.0)
    assert lesson.later(60).of("scene") == (roles.ABSENT, None) and lesson.said == []


def test_two_of_one_kind_that_change_sockets_are_nobody_s():
    """Acceptance 4b. Windows gives each the other's link: whoever believed the link would show the wrist as the tower. Nothing
    is opened in either role, and the student is asked for both."""
    one, two = Camera("one"), Camera("two")
    pc = PC(one, two)
    lesson = Lesson(pc, scene=one, gripper=two)
    links = one.link(), two.link()
    pc.pull(one)
    lesson.later(0.5)
    pc.pull(two)
    lesson.later(0.5)
    pc.plug(one, 2)
    pc.plug(two, 1)
    assert (two.link(), one.link()) == links, "the simulated Windows"
    lesson.later(10)
    assert lesson.of("scene") == (roles.UNSURE, None) and lesson.of("gripper") == (roles.UNSURE, None)
    assert sorted(lesson.said) == [roles.Unsure("gripper", links[1]), roles.Unsure("scene", links[0])]


def test_the_first_of_two_that_comes_back_is_not_believed_either():
    one, two = Camera("one"), Camera("two")
    pc = PC(one, two)
    lesson = Lesson(pc, scene=one, gripper=two)
    pc.pull(one)
    pc.pull(two)
    lesson.later(0.5)
    pc.plug(two, 1)
    lesson.later(0.5)
    assert lesson.of("scene") == (roles.UNSURE, None)


def test_two_of_different_kinds_never_make_each_other_doubtful():
    """The V1's two cameras, both pulled at once and both plugged in elsewhere: each kind is a question of its own."""
    tower, wrist = Camera("tower"), Camera("wrist", WRIST_KIND)
    pc = PC(tower, wrist)
    lesson = Lesson(pc, scene=tower, gripper=wrist)
    pc.pull(tower), pc.pull(wrist)
    lesson.later(1.0)
    pc.plug(tower, 3)
    assert lesson.later(3).of("scene") == (roles.HERE, "tower") and lesson.of("gripper") == (roles.LOST, None)
    pc.plug(wrist, 4)
    assert lesson.later(3).of("gripper") == (roles.HERE, "wrist")


def test_one_of_two_that_goes_and_comes_back_is_itself():
    one, two = Camera("one"), Camera("two")
    pc = PC(one, two)
    lesson = Lesson(pc, scene=one, gripper=two)
    pc.pull(one)
    lesson.later(3)
    pc.plug(one, 1)
    lesson.later(3)
    assert lesson.of("scene") == (roles.HERE, "one") and lesson.of("gripper") == (roles.HERE, "two") and lesson.said == []


def test_a_spare_that_was_there_all_the_time_never_takes_the_role():
    """Three webcams of a class set at one PC: the one without a role is of the same kind, and it is not the one that fell out."""
    one, spare = Camera("one"), Camera("spare")
    pc = PC(one, spare)
    lesson = Lesson(pc, scene=one)
    pc.pull(one)
    assert lesson.later(60).of("scene") == (roles.LOST, None) and lesson.said == []
    pc.plug(one, 5)
    assert lesson.later(3).of("scene") == (roles.HERE, "one")


def test_two_new_ones_of_the_kind_are_one_too_many():
    one = Camera("one")
    pc = PC(one)
    lesson = Lesson(pc, scene=one)
    pc.pull(one)
    lesson.later(0.5)
    pc.plug(Camera("another"), 6)
    pc.plug(one, 5)
    assert lesson.later(3).of("scene") == (roles.UNSURE, None)


def test_a_cable_with_a_loose_contact_is_seen_although_the_list_is_the_same():
    """It went and came between two looks. With one of its kind that is nothing; with two that both did it is a doubt."""
    one, two = Camera("one"), Camera("two")
    pc = PC(one, two)
    lesson = Lesson(pc, scene=one, gripper=two)
    pc.pull(one), pc.plug(one, 1)
    lesson.later(0.5)
    assert lesson.of("scene") == (roles.HERE, "one") and lesson.said == []
    pc.pull(one), pc.pull(two), pc.plug(one, 2), pc.plug(two, 1)
    lesson.later(0.5)
    assert lesson.of("scene") == (roles.UNSURE, None) and lesson.of("gripper") == (roles.UNSURE, None)


def test_a_serial_number_is_known_in_every_socket():
    one = Camera("one", serial="SN0001")
    pc = PC(one)
    lesson = Lesson(pc, scene=one)
    pc.pull(one)
    lesson.later(0.5)
    pc.plug(one, 7)
    lesson.later(0.5)
    assert lesson.of("scene") == (roles.HERE, "one") and lesson.said == []


def test_the_next_tier_does_not_forget_what_was_seen():
    """A tier that crashed gets the same roles a second time while a camera is out: the spare still is not that camera. Roles the
    student gave anew are another thing."""
    one, spare = Camera("one"), Camera("spare")
    pc = PC(one, spare)
    lesson = Lesson(pc, scene=one)
    chosen = given(scene=one)
    pc.pull(one)
    lesson.later(1)
    lesson.roles.assign(chosen, pc.plugged(), lesson.now)
    assert lesson.later(60).of("scene") == (roles.LOST, None)
    lesson.roles.assign(given(scene=spare), pc.plugged(), lesson.now)
    assert lesson.of("scene") == (roles.HERE, "spare")
    lesson.roles.assign([], pc.plugged(), lesson.now)
    assert lesson.roles.of("scene") == (roles.UNSURE, None), "a role nobody gave a camera"


@pytest.mark.parametrize("number", range(40))
def test_a_walk_never_gives_a_role_to_another_camera(number):
    """Cameras of one kind and of two, with and without serial numbers, pulled, plugged and swapped between looks."""
    dice = random.Random(number)
    kinds = [TOWER_KIND, WRIST_KIND] if number % 2 else [TOWER_KIND]
    cameras = [Camera(f"c{at}", dice.choice(kinds), serial=f"SN{at}" if dice.random() < 0.2 else "") for at in range(4)]
    pc = PC(*cameras)
    chosen = {"scene": cameras[0], "gripper": cameras[1]}
    lesson = Lesson(pc, **chosen)
    drawer, unsure, moved = [], 0, 0
    for step in range(400):
        for _ in range(dice.choice((0, 0, 1, 1, 2, 3))):
            free = [socket for socket in range(1, 6) if socket not in [camera.socket for camera in pc.cameras]]
            if drawer and free and dice.random() < 0.5:
                camera = drawer.pop(dice.randrange(len(drawer)))
                pc.plug(camera, dice.choice(free))
            elif pc.cameras:
                camera = dice.choice(pc.cameras)
                pc.pull(camera)
                drawer.append(camera)
        lesson.later(dice.choice((0.5, 0.5, 1.0, 2.5)))
        for role, camera in chosen.items():
            state, name = lesson.of(role)
            if state == roles.HERE:
                assert name == camera.name, (number, step, role, lesson.said)
            elif state == roles.UNSURE:
                unsure += 1
        if all(lesson.roles.of(role)[0] == roles.UNSURE for role in chosen):
            while drawer:                                        # the student plugs in what lies there and assigns anew
                pc.plug(drawer.pop(), next(socket for socket in range(1, 6)
                                           if socket not in [camera.socket for camera in pc.cameras]))
            first, second = dice.sample(pc.cameras, 2)
            chosen = {"scene": first, "gripper": second}
            lesson.roles.assign(given(**chosen), pc.plugged(), lesson.now)
        moved = sum(isinstance(said, roles.Moved) for said in lesson.said)
    assert unsure or moved, "the walk met nothing"
