# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""No camera ever takes another one's role, and what the student chose is what counts (spec C, C4-10b (a), acceptance 4 and 4b;
``edubotics_capture.roles``).

``fake_pc.PC`` gives a camera the link Windows would: from its socket, when it has no serial number of its own. ``Lesson`` is
the kit, the PC and a clock: what the rules find out goes into the kit's entries, as the station writes it. Whole lives at
random, held to what the rules promise by a world that knows each camera, are ``test_capture_worlds.py``.
"""

from __future__ import annotations

from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import fake_pc  # noqa: E402
from fake_pc import PC, TOWER_KIND, WRIST_KIND, Camera  # noqa: E402
from edubotics_capture import mf_devices, roles  # noqa: E402  (fake_pc put native/capture on the path)

pytestmark = pytest.mark.depsfree


class Lesson:
    """A student who chooses, a PC, the kit, and an app that looks once a second."""

    def __init__(self, pc: PC, **chosen: Camera) -> None:
        self.pc, self.now, self.kit, self.said = pc, 100.0, [], []
        self.roles = roles.Roles()
        self.choose(**chosen)

    def choose(self, **chosen: Camera) -> "Lesson":
        """By the page's list of now."""
        self.kit = fake_pc.entries(self.roles, self.pc, **chosen)
        return self.start()

    def start(self) -> "Lesson":
        """A robot tier begins: the kit is brought again."""
        self._hear(self.roles.assign([dict(entry) for entry in self.kit], self.pc.plugged(), self.now))
        return self

    def app_starts_anew(self) -> "Lesson":
        self.roles = roles.Roles()
        return self.start()

    def _hear(self, news: list) -> None:
        self.said += news
        for known in news:
            self.kit = [{"role": known.role, "path": known.path, "name": known.name, "arrived": known.arrived, "sure": known.sure}
                        if (entry["role"], (entry["path"], entry["arrived"])) == (known.role, known.was) else entry
                        for entry in self.kit]

    def later(self, seconds: float) -> "Lesson":
        for _ in range(int(seconds)):
            self.now += 1.0
            self._hear(self.roles.look(self.pc.plugged(), self.now))
        return self

    def of(self, role: str) -> tuple:
        """The state of a role, and the name of the camera its link leads to."""
        state, link = self.roles.of(role)
        there = next((camera.name for camera in self.pc.cameras if camera.link() == link), None)
        return state, there

    def sure(self, role: str) -> str:
        return next(entry["sure"] for entry in self.kit if entry["role"] == role)


def v1() -> tuple:
    """The V1's kit: two cameras of two models."""
    tower, wrist = Camera("tower"), Camera("wrist", WRIST_KIND)
    pc = PC(tower, wrist)
    return pc, tower, wrist, Lesson(pc, scene=tower, gripper=wrist)


def twins(**how) -> tuple:
    one, two = Camera("one", **how), Camera("two", **how)
    pc = PC(one, two)
    return pc, one, two, Lesson(pc, scene=one, gripper=two)


# ── one camera of its model ──────────────────────────────────────────────────────────────────────────────────

def test_a_camera_that_is_pulled_and_comes_back_is_the_same_one():
    pc, tower, _, lesson = v1()
    assert lesson.of("scene") == (roles.HERE, "tower") and lesson.of("gripper") == (roles.HERE, "wrist")
    pc.pull(tower)
    lesson.later(5)
    assert lesson.of("scene") == (roles.LOST, None) and lesson.of("gripper") == (roles.HERE, "wrist")
    pc.plug(tower, 1)
    assert lesson.later(1).of("scene") == (roles.HERE, "tower")


def test_a_camera_in_another_socket_takes_its_role_with_it():
    """Acceptance 4b: a new link, the one camera of its model that came, 2.0 s later; the kit is told the new link once."""
    pc, tower, _, lesson = v1()
    before = lesson.kit[0]
    pc.pull(tower)
    pc.plug(tower, 3)
    assert lesson.later(1).of("scene") == (roles.LOST, None), "it may be put back where it was"
    assert lesson.later(1).of("scene") == (roles.HERE, "tower")
    (known,) = lesson.said
    assert known == roles.Known("scene", (before["path"], before["arrived"]), tower.link(),
                                "Innomaker-U20CAM-1080P (USB-Anschluss 3, Hub 1)", tower.arrived, roles.COUNTED)
    lesson.later(5)
    assert len(lesson.said) == 1 and lesson.kit[0]["path"] == tower.link()


def test_a_camera_that_was_moved_while_the_app_was_off_is_found_too():
    pc, tower, _, lesson = v1()
    pc.pull(tower)
    pc.plug(tower, 4)
    assert lesson.app_starts_anew().of("scene") == (roles.HERE, "tower") and lesson.kit[0]["path"] == tower.link()


@pytest.mark.parametrize("gap", [0.3, 0.6, 1.0, 1.5])
@pytest.mark.parametrize("contact", [0.3, 0.6, 1.0])
@pytest.mark.parametrize("off", [0.1, 0.3, 0.6])
def test_a_plug_that_bounces_is_no_doubt(gap, contact, off):
    """Out of one socket, into another, contact lost and found: 210 of these 360 ended in „nobody can say" for the only camera
    of its model there was. At ten moments between two looks."""
    for phase in range(10):
        pc, tower, wrist, _ = v1()
        rules = roles.Roles()
        rules.assign(fake_pc.entries(rules, pc, scene=tower, gripper=wrist), pc.plugged(), 0.0)
        moves = [(5.0, None), (5 + gap, 3), (5 + gap + contact, None), (5 + gap + contact + off, 3)]
        for second in range(15):
            now = 1 + phase / 10 + second
            while moves and moves[0][0] <= now:
                _, socket = moves.pop(0)
                pc.pull(tower) if socket is None else pc.plug(tower, socket)
            rules.look(pc.plugged(), now)
        assert rules.of("scene") == (roles.HERE, tower.link()) and rules.of("gripper") == (roles.HERE, wrist.link())


def test_the_wrong_socket_for_a_moment_and_back_into_its_own():
    pc, tower, _, lesson = v1()
    pc.pull(tower)
    pc.plug(tower, 5)
    lesson.later(1)
    pc.pull(tower)
    pc.plug(tower, 1)
    assert lesson.later(1).of("scene") == (roles.HERE, "tower"), "its own link needs no two seconds"


def test_a_camera_that_is_not_plugged_in_is_absent_and_no_other_model_takes_its_place():
    pc, tower, wrist, lesson = v1()
    pc.pull(tower), pc.pull(wrist)
    pc.plug(wrist, 1)                            # in the very same socket
    lesson.app_starts_anew().later(60)
    assert lesson.of("scene") == (roles.ABSENT, None) and lesson.of("gripper") == (roles.HERE, "wrist")


def test_two_of_different_models_never_make_each_other_doubtful():
    pc, tower, wrist, lesson = v1()
    pc.pull(tower), pc.pull(wrist)
    lesson.later(1)
    pc.plug(tower, 3)
    assert lesson.later(3).of("scene") == (roles.HERE, "tower") and lesson.of("gripper") == (roles.LOST, None)
    pc.plug(wrist, 4)
    assert lesson.later(3).of("gripper") == (roles.HERE, "wrist")


# ── the student's word ───────────────────────────────────────────────────────────────────────────────────────

def test_a_choice_that_names_the_same_links_as_the_last_one_counts():
    """The kit went to another desk: both cables out and back into the same sockets. Both roles are nobody's, the student
    assigns as told, and it stayed so until the app was started anew: the links were the old ones."""
    pc, one, two, lesson = twins()
    pc.pull(one), pc.pull(two)
    lesson.later(3)
    pc.plug(one, 1), pc.plug(two, 2)
    lesson.later(1)
    assert lesson.of("scene") == lesson.of("gripper") == (roles.UNSURE, None)
    lesson.choose(scene=one, gripper=two)
    assert lesson.of("scene") == (roles.HERE, "one") and lesson.of("gripper") == (roles.HERE, "two")


def test_a_wrong_guess_is_corrected_by_the_student():
    """Another one of the model was plugged in while the scene's was away, and was taken for it. The right one comes back, and
    the student chooses it: under the link it always had, which the role had left meanwhile."""
    right = Camera("right")
    pc = PC(right)
    lesson = Lesson(pc, scene=right)
    pc.pull(right)
    lesson.later(3)
    pc.plug(Camera("another"), 3)
    assert lesson.later(3).of("scene") == (roles.HERE, "another"), "accepted: nobody ever saw two of them"
    pc.plug(right, 1)
    assert lesson.later(1).of("scene") == (roles.UNSURE, None), "now there are two, and the guess is no longer one"
    assert lesson.choose(scene=right).of("scene") == (roles.HERE, "right")
    assert lesson.start().later(30).of("scene") == (roles.HERE, "right")


def test_a_kit_that_lags_behind_is_brought_up_to_date():
    """The robot tier died in the moment a camera had moved, and brings the entry of before."""
    pc, tower, _, lesson = v1()
    old = [dict(entry) for entry in lesson.kit]
    pc.pull(tower)
    pc.plug(tower, 4)
    lesson.later(4)
    lesson.kit = old
    lesson.start()
    assert lesson.of("scene") == (roles.HERE, "tower") and lesson.kit[0]["path"] == tower.link()


def test_a_choice_of_the_very_camera_that_had_become_doubtful_counts():
    """It never moved: another one of its model came, and it had been found by its model alone. The student looks and chooses it."""
    pc, tower, _, lesson = v1()
    pc.pull(tower)
    lesson.later(1)
    pc.plug(tower, 3)
    assert lesson.later(4).sure("scene") == roles.COUNTED
    pc.plug(Camera("another"), 5)
    assert lesson.later(1).of("scene") == (roles.UNSURE, None)
    assert lesson.choose(scene=tower).of("scene") == (roles.HERE, "tower") and lesson.sure("scene") == roles.TWIN
    assert lesson.start().later(9).of("scene") == (roles.HERE, "tower")


def test_what_nobody_can_say_stays_so_until_the_student_chooses():
    pc, one, two, lesson = twins()
    pc.pull(one)
    lesson.later(5)
    pc.plug(one, 1)
    lesson.later(1)
    assert lesson.sure("scene") == roles.NOBODY and lesson.roles.doubts() == ["scene"]
    said = len(lesson.said)
    lesson.start().later(60).app_starts_anew().later(60)
    assert lesson.of("scene") == (roles.UNSURE, None) and lesson.of("gripper") == (roles.HERE, "two") and len(lesson.said) == said


# ── two of one model ─────────────────────────────────────────────────────────────────────────────────────────

def test_a_twin_that_was_seen_before_the_kit_was_known_counts():
    """The first look of an app comes before the station has told the roles."""
    one, two, three = Camera("one"), Camera("two"), Camera("three")
    pc = PC(one)
    lesson = Lesson(pc, scene=one)
    pc.pull(one), pc.plug(two, 2), pc.plug(three, 3)
    lesson.roles = roles.Roles()
    lesson.roles.look(pc.plugged(), lesson.now)
    pc.pull(three)
    lesson.roles.look(pc.plugged(), lesson.now + 1)
    assert lesson.start().later(5).of("scene") == (roles.UNSURE, None), "two might be anybody's"


def test_the_page_says_which_cameras_have_a_twin():
    pc, one, two, lesson = twins()
    pc.plug(Camera("wrist", WRIST_KIND), 5)
    assert [choice["sure"] for choice in lesson.roles.choices(pc.plugged())] == [roles.TWIN, roles.TWIN, roles.ALONE]
    pc.pull(two)
    assert [choice["sure"] for choice in lesson.roles.choices(pc.plugged())] == [roles.TWIN, roles.ALONE], "it is not far"


def test_two_of_one_model_that_change_sockets_are_nobody_s():
    """Acceptance 4b. Windows gives each the other's link: whoever believed the link would show the wrist as the tower."""
    pc, one, two, lesson = twins()
    links = one.link(), two.link()
    pc.pull(one), pc.pull(two)
    lesson.later(1)
    pc.plug(one, 2), pc.plug(two, 1)
    assert (two.link(), one.link()) == links, "the simulated Windows"
    lesson.later(10)
    assert lesson.of("scene") == lesson.of("gripper") == (roles.UNSURE, None)
    assert [known.sure for known in lesson.said] == [roles.NOBODY] * 2


@pytest.mark.parametrize("quick", [True, False])
def test_the_first_of_two_that_comes_back_is_not_believed_either(quick):
    pc, one, two, lesson = twins()
    pc.pull(one), pc.pull(two)
    if not quick:
        lesson.later(3)
    pc.plug(two, 1)
    assert lesson.later(1).of("scene") == (roles.UNSURE, None)


def test_a_twin_that_went_for_longer_than_a_bounce_is_asked_for():
    """The other one never moved. But what came may be a third one: in a class of the same webcams a spare is ordinary."""
    pc, one, two, lesson = twins()
    pc.pull(one)
    lesson.later(2)
    pc.plug(one, 1)
    assert lesson.later(1).of("scene") == (roles.UNSURE, None) and lesson.of("gripper") == (roles.HERE, "two")


@pytest.mark.parametrize("out", [0.2, 0.5, 1.0])
def test_a_twin_out_of_the_hand_is_not_the_one_that_was_pulled(out):
    """One of the two has been in the hand for a while; the other one is pulled, and it goes into that socket. For 1.5 s that was
    taken for a plug that bounced: twelve of fourteen times the wrist showed the tower's pictures. At twenty moments between
    two looks."""
    for phase in range(20):
        pc, one, two, _ = twins()
        rules = roles.Roles()
        rules.assign(fake_pc.entries(rules, pc, scene=one, gripper=two), pc.plugged(), 0.0)
        moves = [(5.0, lambda: pc.pull(one)), (8.0, lambda: pc.pull(two)), (8.0 + out, lambda: pc.plug(one, 2))]
        for second in range(14):
            while moves and moves[0][0] <= second + phase / 20:
                moves.pop(0)[1]()
            rules.look(pc.plugged(), second + phase / 20)
            assert one.socket != 2 or rules.of("gripper")[0] != roles.HERE
        assert rules.of("gripper") == (roles.UNSURE, None)


def test_a_twin_whose_plug_bounces_is_asked_for():
    """Nobody can tell it from the other one out of the hand. The V1's two, which are of two models, come back by themselves."""
    pc, one, two, lesson = twins()
    pc.pull(one), pc.plug(one, 1)
    assert lesson.later(1).of("scene") == (roles.UNSURE, None) and lesson.of("gripper") == (roles.HERE, "two")


def test_a_spare_that_was_there_all_the_time_never_takes_the_role():
    one, spare = Camera("one"), Camera("spare")
    pc = PC(one, spare)
    lesson = Lesson(pc, scene=one)
    pc.pull(one)
    assert lesson.later(60).of("scene") == (roles.LOST, None)
    lesson.app_starts_anew().later(60)
    assert lesson.of("scene") == (roles.UNSURE, None), "after a new start nobody knows any more that it is the spare"


def test_twins_are_known_while_nobody_unplugs_them_and_asked_for_after_a_restart_of_the_pc():
    pc, one, two, lesson = twins()
    lesson.app_starts_anew().later(5)
    assert lesson.of("scene") == (roles.HERE, "one") and lesson.of("gripper") == (roles.HERE, "two") and lesson.said == []
    for camera in (one, two):                    # Windows starts: every device comes anew, in its own socket
        pc.pull(camera), pc.plug(camera, 1 if camera is one else 2)
    lesson.app_starts_anew()
    assert lesson.of("scene") == lesson.of("gripper") == (roles.UNSURE, None)


def test_two_chosen_one_after_the_other_are_twins_as_well():
    """The scene's was chosen while the wrist's lay in the drawer, and the other way round."""
    one, two = Camera("one"), Camera("two")
    pc = PC(one)
    lesson = Lesson(pc, scene=one)
    scene = dict(lesson.kit[0])
    pc.pull(one)
    pc.plug(two, 2)
    fresh = roles.Roles()                        # nobody saw both
    lesson.kit = [scene, *fake_pc.entries(fresh, pc, gripper=two)]
    lesson.roles = fresh
    assert lesson.start().sure("scene") == roles.TWIN and lesson.of("gripper") == (roles.HERE, "two")
    pc.plug(one, 1)
    assert lesson.later(1).of("scene") == (roles.UNSURE, None)


def test_twins_with_numbers_of_their_own_are_known_by_them():
    """In every socket and after every start; also a hub that lost its power."""
    one, two = Camera("one", serial="SN0001"), Camera("two", serial="SN0002")
    pc = PC(one, two)
    lesson = Lesson(pc, scene=one, gripper=two)
    assert lesson.sure("scene") == lesson.sure("gripper") == roles.SERIAL
    pc.pull(one), pc.pull(two)
    lesson.later(5)
    pc.plug(two, 1), pc.plug(one, 2)
    assert lesson.later(1).of("scene") == (roles.HERE, "one") and lesson.of("gripper") == (roles.HERE, "two")
    pc.pull(one)
    assert lesson.app_starts_anew().later(30).of("scene") == (roles.ABSENT, None), "and the other one is never taken for it"
    pc.plug(one, 7)
    assert lesson.later(1).of("scene") == (roles.HERE, "one") and roles.NOBODY not in [known.sure for known in lesson.said]


def test_a_number_is_only_believed_of_a_camera_that_was_seen_with_it():
    """The role's camera, the only one then, was away when two others showed that their numbers differ. Its own link is a
    socket's, and anybody's who is in it."""
    one = Camera("one")
    pc = PC(one)
    lesson = Lesson(pc, scene=one)
    pc.pull(one)
    lesson.later(1)
    for number, socket in ((1, 3), (2, 4)):
        pc.plug(Camera(f"numbered {number}", serial=f"SN{number}"), socket)
    assert lesson.later(1).sure("scene") != roles.SERIAL
    pc.plug(Camera("in its socket"), 1)
    assert lesson.later(5).of("scene") == (roles.UNSURE, None)


def test_a_number_the_whole_model_has_proves_nothing():
    """Some makers give every camera the same one; Windows gives it to the one that came first."""
    pc, one, two, lesson = twins(serial="SN0001")
    assert lesson.sure("scene") == lesson.sure("gripper") == roles.TWIN
    pc.pull(one), pc.pull(two)
    lesson.later(3)
    pc.plug(two, 2), pc.plug(one, 1)
    assert lesson.later(1).of("scene") == lesson.of("gripper") == (roles.UNSURE, None)


# ── what the kit knows ───────────────────────────────────────────────────────────────────────────────────────

def test_a_link_that_is_another_model_now_is_not_believed():
    """Two models with one maker's number and one serial number: the link goes to the one that came first."""
    tower = Camera("tower", ("0c45", "6366", "Innomaker-U20CAM-1080P"), serial="SN0001")
    wrist = Camera("wrist", ("0c45", "6366", "Innomaker-U20CAM-720P"), serial="SN0001")
    pc = PC(tower, wrist)
    lesson = Lesson(pc, scene=tower, gripper=wrist)
    link = tower.link()
    for camera in (tower, wrist):
        pc.pull(camera)
    pc.plug(wrist, 2), pc.plug(tower, 1)
    assert wrist.link() == link, "the simulated Windows"
    lesson.app_starts_anew()
    assert lesson.of("scene") == (roles.HERE, "tower") and lesson.of("gripper") == (roles.HERE, "wrist")


def test_a_camera_the_lesson_does_not_use_is_known_all_the_same():
    """The kit's wrist camera is switched off. It is of the scene's model, and the scene's is not plugged in."""
    pc, one, two, lesson = twins()
    pc.pull(one)
    lesson.app_starts_anew().later(30)
    assert lesson.of("scene") == (roles.ABSENT, None) and lesson.of("gripper") == (roles.HERE, "two")


def timed(pc: PC, how: str) -> list:
    """As a PC lists its cameras that gives no times, or whose times are from before its start (its clock was set since)."""
    return [device._replace(arrived=0) if how == "none" else device._replace(is_from_before=True) for device in pc.plugged()]


@pytest.mark.parametrize("how", ["none", "from before"])
def test_a_time_that_says_nothing_is_no_proof_but_the_student_s_choice_is(how):
    """Two of a model. This process heard the choice and saw both there ever since: they are who they are, also for a lesson that
    starts. The next process knows a kit and no more, and asks; whether it looks first, hears of the kit first, or has listed
    the cameras for a page on which nobody chose."""
    pc, one, two, _ = twins()
    rules = roles.Roles()
    rules.look(timed(pc, how), 0.0)
    offered = {choice["path"]: choice for choice in rules.choices(timed(pc, how))}
    kit = [{**offered[one.link()], "role": "scene"}, {**offered[two.link()], "role": "gripper"}]
    for now, chosen in ((1.0, kit), (2.0, ())):
        assert rules.assign([dict(entry) for entry in kit], None, now, chosen) == []
        assert rules.look(timed(pc, how), now + 0.5) == [] and rules.of("scene") == (roles.HERE, one.link())
    for first in ("a look", "the kit", "a list"):
        later = roles.Roles()
        news = later.look(timed(pc, how), 3.0) if first != "the kit" else []
        if first == "a list":
            later.choices(timed(pc, how))
        news += later.assign([dict(entry) for entry in kit], None, 3.0)
        news += later.look(timed(pc, how), 4.0)
        assert later.of("scene") == later.of("gripper") == (roles.UNSURE, None)
        assert [known.sure for known in news] == [roles.NOBODY] * 2
    pc.pull(one)
    rules.look(timed(pc, how), 5.0)
    pc.plug(one, 1)
    rules.look(timed(pc, how), 6.0)
    assert rules.of("scene") == (roles.UNSURE, None) and rules.of("gripper") == (roles.HERE, two.link())


@pytest.mark.parametrize("how", ["none", "from before"])
def test_the_v1_s_two_need_no_time(how):
    pc, tower, wrist, _ = v1()
    rules = roles.Roles()
    rules.look(timed(pc, how), 0.0)
    kit = [{**choice, "role": role} for choice, role in zip(rules.choices(timed(pc, how)), ("scene", "gripper"))]
    later = roles.Roles()
    later.look(timed(pc, how), 1.0)
    later.assign(kit, None, 1.0)
    assert later.of("scene") == (roles.HERE, tower.link()) and later.of("gripper") == (roles.HERE, wrist.link())


def test_two_models_under_one_link_with_no_time_are_two_cameras():
    """One maker's number and one serial number in both: the link is whose who came first. With 0 for a time as well, everything
    but the name is equal, and one belief served two roles."""
    tower, wrist = (Camera(name, ("0c45", "6366", name), serial="SN0001") for name in ("tower", "wrist"))
    pc = PC(tower, wrist)
    rules = roles.Roles()
    kit = fake_pc.entries(rules, pc, scene=tower, gripper=wrist)
    kit = [{**entry, "arrived": 0} for entry in kit]
    rules.look(timed(pc, "none"), 0.0)
    rules.assign([dict(entry) for entry in kit], None, 0.0, kit)
    pc.pull(tower), pc.pull(wrist)
    rules.look(timed(pc, "none"), 1.0)
    pc.plug(wrist, 2), pc.plug(tower, 1)         # the wrist's has the number now, and the link the tower's had
    rules.look(timed(pc, "none"), 2.0)
    rules.assign([dict(entry) for entry in kit], None, 5.0)
    rules.look(timed(pc, "none"), 9.0)
    assert rules.of("scene") == (roles.HERE, tower.link()) and rules.of("gripper") == (roles.HERE, wrist.link())


@pytest.mark.parametrize("kind", [("", "", "Kamera"), ("0c45", "6366", "")])
def test_a_camera_without_a_model_is_only_found_under_its_own_link(kind):
    """No VID and PID, or no name: two such are not of one model by lacking the same thing. In its own socket it comes back."""
    numbers = f"vid_{kind[0]}&pid_{kind[1]}" if kind[0] else "integrated"

    def device(socket: int, arrived: int):
        return mf_devices.Device(rf"\\?\usb#{numbers}#{socket}#{{x}}\global", kind[2], arrived, f"Port_#{socket:04}.Hub_#0001")
    rules = roles.Roles()
    rules.look([device(1, 10)], 0.0)
    rules.assign([{**rules.choices([device(1, 10)])[0], "role": "scene"}], None, 0.0)
    rules.look([], 1.0)
    rules.look([device(2, 20)], 2.0)
    assert rules.look([device(2, 20)], 9.0) == [] and rules.of("scene") == (roles.LOST, None)
    rules.look([device(1, 30)], 10.0)
    assert rules.of("scene") == (roles.HERE, device(1, 30).link)


def test_a_model_of_which_one_number_is_in_two_cameras_never_goes_by_numbers_again():
    """Two showed that their numbers differ, and a third one that has one of them was there before. An app that starts anew has
    not seen that one; the kit says so."""
    one, two, three = Camera("one", serial="SN1"), Camera("two", serial="SN2"), Camera("three", serial="SN1")
    pc = PC(one, two)
    lesson = Lesson(pc, scene=one, gripper=two)
    assert lesson.sure("scene") == roles.SERIAL
    pc.plug(three, 5)
    lesson.later(1)
    pc.pull(three)
    assert lesson.app_starts_anew().later(2).sure("scene") == roles.TWIN
    pc.pull(one)
    pc.plug(three, 5)
    assert three.link() == lesson.kit[0]["path"], "the simulated Windows"
    assert lesson.later(2).of("scene") == (roles.UNSURE, None)


def test_a_role_nobody_gave_a_camera_is_nobody_s():
    assert roles.Roles().of("scene") == (roles.UNSURE, None) and roles.Roles().doubts() == []


def test_before_the_first_look_nobody_says_anything():
    rules = roles.Roles()
    assert rules.assign([{"role": "scene", "path": "x", "name": "y", "arrived": 1, "sure": roles.ALONE}], None, 0.0) == []
    assert rules.of("scene") == (roles.ABSENT, None)


def test_a_name_survives_the_kit():
    """The kit keeps one printable line; what cannot stand in one made the camera another model at the next start."""
    for name in ("USB Camera ", "USB\u00a0Camera", "USB Camera\u200b", " x" * 80, "Kamera (USB 2.0)"):
        for place in ("", "Port_#0001.Hub_#0002"):
            device = mf_devices.Device("l#vid_0c45&pid_6366#", name, 1, place)
            kept = "".join(filter(str.isprintable, mf_devices.title(device)))[:100].strip()
            assert mf_devices.model(device.link, kept) == mf_devices.model_of(device), (name, place)
