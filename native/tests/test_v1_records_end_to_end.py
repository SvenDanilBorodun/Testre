# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What a pupil did is what the dataset holds (spec C, C5-01): somebody leads the arm in a way that says when, the V1 records it
through every process of the product, and LeRobot reads it back (``tools/led_arm.py``).

Every frame of every take that was kept is held in milliseconds against the hand, the pictures and the arm's servos, over a robot
tier that stands still, answers of the leader that come late and answers that are lost. A tier that only stood still loses nothing,
since the recorder waits for what is late; a take with a real hole is recorded again rather than kept. And a tier that is killed in
the third take loses that one alone.

The soft board is C and needs a compiler (on Windows MinGW-w64's), as every test on spec B's arm."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import time

import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE / "tools"), str(HERE)]
import test_arm_link_on_a_serial_line  # noqa: E402,F401  (the paths of the board, the arm link and the line)
from edubotics_devboard import feetech_sim, serial_line  # noqa: E402
import product_path  # noqa: E402,F401  (the app's roots)
import family  # noqa: E402
import led_arm  # noqa: E402
import reference_paths  # noqa: E402
from test_robot_tier_boot import tier_environment  # noqa: E402

pytestmark = pytest.mark.stack
sys.path.append(reference_paths.abspath(reference_paths.SERVER_PACKAGE_PARENT))
from physical_ai_server.data_processing import dataset_sync, record_texts_de  # noqa: E402

# Half of the slowest answers seen on a full Windows PC (140 ms, ``test_leader_answers_on_a_full_pc.py``), and a tick of the servo
# with what lies between the moment the simulated line answers and the arm link's two looks at the clock.
ACTION_ERROR_MS = 70 + 3
USUAL_ERROR_MS = 5
# A reading every 10 ms; a busy machine skips some. A frame older than that is a hole, and its take is not kept.
HOLE_MS = 250


@pytest.fixture
def environment(tmp_path):
    """LeRobot's cache writes its folder's path into the names of its files once more, and pytest's folders have long names: on
    Windows the first save failed. The station gives it a short one, or refuses the start (``robot_env.READ_CACHE``)."""
    with tempfile.TemporaryDirectory(prefix="c", ignore_cleanup_errors=True) as cache:
        yield tier_environment(tmp_path, EDUBOTICS_WRIST_CAMERA="1", HF_DATASETS_CACHE=cache)
        family.nobody_is_left(tmp_path)


def usually(values, share: float) -> float:
    """What this share of the values is no further from 0 than."""
    return sorted(map(abs, values))[min(int(share * len(values)), len(values) - 1)]


def holds_what_was_done(lesson, data, episodes) -> dict:
    """Every frame of these takes against what happened. The numbers go into the test's output."""
    numbers = {}
    for episode in episodes:
        take = led_arm.Take(data, episode, lesson)
        errors, ages, state = take.action_errors_ms(), take.action_ages_ms(), take.state_errors_rad()
        ways = {role: take.picture_errors_ms(role) for role in led_arm.CAMERAS}
        numbers[episode] = {
            "frames": len(errors), "action error ms": [round(min(errors), 1), round(max(errors), 1)],
            "action age ms": [round(min(ages), 1), round(sorted(ages)[len(ages) // 2], 1), round(max(ages), 1)],
            "newer readings": max(take.newer_readings()),
            "picture age ms": {role: round(max(at - frame.pictures[role] for at, frame in zip(take.instants(), take.frames)) * 1000, 1)
                               for role in led_arm.CAMERAS},
            "a newer picture passed over ms": {role: round(max(take.passed_over_ms(role)), 1) for role in led_arm.CAMERAS},
            "state error rad": round(max(state), 4), "picture's way ms": {
                role: [round(min(way), 1), round(max(way), 1)] for role, way in ways.items()}}
        print(json.dumps({episode: numbers[episode]}))
        assert usually(errors, 0.5) <= USUAL_ERROR_MS and usually(errors, 0.9) <= ACTION_ERROR_MS, numbers
        # On a computer that is full one answer may take 0.3 s; what the recorder promises of every frame is this.
        assert max(map(abs, errors)) < HOLE_MS and -HOLE_MS < min(ages) and max(ages) < HOLE_MS, numbers
        for role in led_arm.CAMERAS:                # by the picture itself, never by what the column says of it
            assert max(at - frame.pictures[role] for at, frame in zip(take.instants(), take.frames)) * 1000 < HOLE_MS, numbers
        assert numbers[episode]["newer readings"] <= 2, numbers
        for role in led_arm.CAMERAS:
            over = take.passed_over_ms(role)
            if max(over) >= USUAL_ERROR_MS:         # printed: pytest shortens what an assertion says
                print("\n".join([take.around(over.index(max(over))), *(line for line in lesson.tier.log if "capture take" in line)]))
            assert max(over) < USUAL_ERROR_MS, f"episode {episode}: the recorder passed over a newer picture of {role}"
        assert usually(state, 0.9) < 0.06 and max(state) < 0.25, numbers      # 1 rad/s while the arm catches up
        steps = [b.timing["slot_s"] - a.timing["slot_s"] for a, b in zip(take.frames, take.frames[1:])]
        assert min(steps) == pytest.approx(1 / led_arm.FPS, abs=1e-4)
        for role in led_arm.CAMERAS:
            assert -2.0 < min(ways[role]) and max(ways[role]) < 60.0, numbers
            repeats = [frame.timing[f"{role}_repeat"] for frame in take.frames]
            shown = [frame.pictures[role] for frame in take.frames]
            assert all((again == 1.0) == (a == b) for again, a, b in zip(repeats[1:], shown, shown[1:]))
    return numbers


def test_every_frame_holds_what_the_hand_did_when_it_did_it(environment):
    """Four takes: one undisturbed; one in which the tier stands still for 0.4, 0.6 and 0.75 s, which costs nothing and is not even
    spoken of; one in which answers of the leader are lost or come late, each lost one 0.12 s without a reading, so the pupil is told
    and the take is kept; one in which the leader says nothing for 0.35 s, which is recorded again."""
    with led_arm.Lesson(environment) as lesson:
        refused = lesson.starts("fuehren", takes=4)
        assert refused == {"success": False, "message": record_texts_de.TELEOP_OFF_START_DE}
        assert lesson.teleop() == {"success": True, "message": "ok"}
        assert lesson.starts("fuehren", takes=4)["success"]
        lesson.hand.begins()

        lesson.reaches(led_arm.RECORDING, 2)
        time.sleep(0.3)
        for stands_still_s in (0.4, 0.6, 0.75):
            with family.standing_still(lesson.tier.process.pid):
                time.sleep(stands_still_s)
            time.sleep(0.5)

        lesson.reaches(led_arm.RECORDING, 3)
        time.sleep(0.5)
        lesson.line.hands_over_late(None, 0, 0, 0, 0, 0.03, 0, 0, 0.015, 0, 0, 0.06, 0, 0, 0, 0.09)
        time.sleep(1.0)
        lesson.line.hands_over_late(None)

        lesson.reaches(led_arm.RECORDING, 4)
        time.sleep(1.0)
        lesson.leader.set_silent(13)
        time.sleep(0.35)
        lesson.leader.set_silent(13, False)

        assert lesson.ends() == ""
        notices = lesson.tier.notices()
        assert record_texts_de.source_gap_de("leader", None, 4) in " ".join(notices), notices
        assert not [notice for notice in notices if "Episode 2" in notice], (notices, "a tier that stood still costs nothing")
        data = led_arm.Dataset(environment, "fuehren")
        assert data.num_episodes == 4 and data.robot_type == "v1_studio"
        assert data.features["edubotics.timing"]["names"] == [
            "slot_s", "state_age_s", "action_age_s", "scene_image_age_s", "scene_repeat", "gripper_image_age_s", "gripper_repeat"]
        assert data.num_frames == 4 * 4 * led_arm.FPS
        numbers = holds_what_was_done(lesson, data, range(4))
        assert numbers[2]["action age ms"][2] > 60, "what is lost is not waited for"
        assert any("left out" in line for line in lesson.tier.log), "what is not recorded is told in the log"
        assert not any("Traceback" in line for line in lesson.tier.log), lesson.tier.log[-40:]


def test_a_line_that_broke_in_the_lesson_says_why():
    """Everything of a lesson may look right without the last moments of a line."""
    class Loose(serial_line.FeetechBus):
        reads = 0

        def read(self, size):
            self.reads += 1
            if self.reads == 20:
                raise OSError("a loose contact")
            return super().read(size)
    whole, loose = (serial_line.Line(bus(feetech_sim.leader_arm(clock=feetech_sim.RealClock()))) for bus in (serial_line.FeetechBus, Loose))
    end = time.monotonic() + 30
    while loose.failed is None and time.monotonic() < end:
        time.sleep(0.005)
    for line in (whole, loose):
        line.close()
    serial_line.none_broke([whole])
    with pytest.raises(AssertionError, match="(?s)in read.*a loose contact"):
        serial_line.none_broke([whole, loose])


def test_who_stood_still_is_named_and_its_take_is_no_take(environment):
    """A camera that stands still over the beginning of a take: its first frames showed the desk of a while ago. And a whole PC that
    does in the middle of one: no camera is blamed for that."""
    with led_arm.Lesson(environment) as lesson:
        lesson.leads()
        assert lesson.starts("still", takes=2, seconds=3, reset=2)["success"]
        lesson.hand.begins()
        lesson.reaches(led_arm.RESETTING, 2)
        time.sleep(1.2)
        with family.standing_still(lesson.cameras[0].pid):
            lesson.reaches(led_arm.RECORDING, 2)
            time.sleep(0.1)
        lesson.reaches(led_arm.RESETTING, 2)
        assert record_texts_de.source_gap_de("camera", "scene", 2) in lesson.tier.notices()[-1]
        lesson.reaches(led_arm.RECORDING, 2)
        time.sleep(1.0)
        with family.standing_still(lesson.tier.process.pid), family.standing_still(lesson.cameras[0].pid), family.standing_still(
                lesson.cameras[1].pid):
            time.sleep(0.6)
        assert lesson.ends() == ""
        assert record_texts_de.source_gap_de("pc", None, 2) in " ".join(lesson.tier.notices()), lesson.tier.notices()
        data = led_arm.Dataset(environment, "still")
        assert data.num_episodes == 2
        holds_what_was_done(lesson, data, range(2))


@pytest.mark.parametrize("fps", [5, 8])
def test_a_loose_cable_is_named_however_few_frames_a_second(environment, fps):
    """At 9 and fewer every ordinary tick was once taken for a late one, and the computer was blamed for the leader's cable."""
    with led_arm.Lesson(environment) as lesson:
        lesson.leads()
        assert lesson.starts("wenige", takes=2, seconds=3, fps=fps)["success"]
        lesson.hand.begins()
        lesson.reaches(led_arm.RECORDING, 2)
        time.sleep(1.0)
        lesson.leader.set_silent(13)
        time.sleep(0.6)
        lesson.leader.set_silent(13, False)
        assert lesson.ends() == ""
        assert lesson.tier.notices() == ["[WARNUNG] " + record_texts_de.source_gap_de("leader", None, 2)]
        data = led_arm.Dataset(environment, "wenige")
        assert (data.num_episodes, data.num_frames, data.fps) == (2, 2 * 3 * fps, fps)


def test_a_press_counts_for_the_moment_it_was_made(environment):
    """The tier stood still and is 0.4 s behind when „Jetzt speichern" comes, and again when „Beenden" does: what the hand did until
    then is in the take, and nothing it did afterwards. A lesson in which the recorder itself says that the whole computer stood
    still is no lesson about that (a take with a hole is no take, and „Beenden" records none again): then the next one is."""
    with led_arm.Lesson(environment) as lesson:
        lesson.leads()
        lesson.hand.begins()
        for lessons, name in enumerate(("gedrueckt", "nochmal", "dreimal"), 1):
            heard, told = [], len(lesson.tier.notices())
            assert lesson.starts(name, takes=5, seconds=30)["success"]
            for take, command in enumerate((led_arm.MOVE_TO_NEXT, led_arm.FINISH), 1):
                lesson.reaches(led_arm.RECORDING, take)
                time.sleep(1.6)
                with family.standing_still(lesson.tier.process.pid):
                    time.sleep(0.4)
                heard.append(lesson.presses(command))
            assert lesson.ends() == ""
            if not any("Der Rechner hatte kurz zu viel zu tun" in notice for notice in lesson.tier.notices()[told:]):
                break
        print(json.dumps({"lessons": lessons}))
        data = led_arm.Dataset(environment, name)
        assert data.num_episodes == 2, lesson.tier.notices()
        holds_what_was_done(lesson, data, range(2))
        for take, (before, after) in enumerate(heard):
            last = led_arm.Take(data, take, lesson).instants()[-1]
            print(json.dumps({"take": take, "its last frame before the press ms": [round((before - last) * 1000, 1), round((after - last) * 1000, 1)]}))
            assert before - 1 / led_arm.FPS - 0.005 <= last <= after + 0.005


def test_an_arm_that_stops_following_ends_the_session_and_keeps_what_was_saved(environment):
    with led_arm.Lesson(environment) as lesson:
        lesson.leads()
        assert lesson.starts("losgelassen", takes=3, seconds=2)["success"]
        lesson.hand.begins()
        lesson.reaches(led_arm.RECORDING, 2)
        time.sleep(0.5)
        assert lesson.teleop(False)["success"]
        lesson.ends()
        assert record_texts_de.source_stop_de("leader", None, take_dropped=True) in lesson.tier.notices()[-1]
        data = led_arm.Dataset(environment, "losgelassen")
        assert data.num_episodes == 1
        holds_what_was_done(lesson, data, [0])
        assert lesson.starts("losgelassen", takes=1) == {"success": False, "message": record_texts_de.TELEOP_OFF_START_DE}


def test_a_robot_tier_that_slept_ends_the_session_and_makes_up_for_nothing(environment):
    """Its clock is five seconds on. The board heard no heartbeat, so the arm stopped following; the recorder waits two seconds for
    a leader, ends the session, says that it was the computer and no cable, and keeps the take before."""
    with led_arm.Lesson(environment) as lesson:
        lesson.leads()
        assert lesson.starts("geschlafen", takes=3, seconds=4)["success"]
        lesson.hand.begins()
        lesson.reaches(led_arm.RECORDING, 2)
        time.sleep(0.5)
        with family.standing_still(lesson.tier.process.pid):
            time.sleep(5.0)
        woke = time.monotonic()
        lesson.ends(30.0)
        assert time.monotonic() - woke < 10.0
        assert lesson.tier.notices()[-1].endswith(record_texts_de.source_stop_de("pc", None, take_dropped=True))
        data = led_arm.Dataset(environment, "geschlafen")
        assert data.num_episodes == 1
        holds_what_was_done(lesson, data, [0])


def test_a_tier_killed_in_the_third_take_loses_that_one_alone(environment):
    """Acceptance 12: two takes with „Privat" and the end; the same name again with „Öffentlich", two more; killed in the next one.
    The app comes back, all four are there, a Start goes on under the same name, and which takes are private is still known."""
    taken = 0
    with led_arm.Lesson(environment) as lesson:
        lesson.leads()
        lesson.hand.begins()
        for takes in (2, 3):
            assert lesson.starts("abbruch", takes=takes, seconds=2, private=takes == 2)["success"]
            if takes == 3:
                lesson.reaches(led_arm.RECORDING, 3)
                time.sleep(1.0)
                lesson.tier.dies()
                break
            lesson.ends()
        holds_what_was_done(lesson, data := led_arm.Dataset(environment, "abbruch"), range(4))
        taken = data.num_episodes
    assert taken == 4
    with led_arm.Lesson(environment) as lesson:
        # The robot looks at what the crash left by itself, once, and a Start in that moment is refused (``_judge_interrupted``).
        ready = lesson.tier.said("ready")[0]["at"]
        lesson.tier.until(lambda: any("interrupted session of anna/v1_studio_abbruch: intact" in line for line in lesson.tier.log), 60.0)
        print(json.dumps({"the dataset is free again after its crash, s after the tier was ready": round(time.monotonic() - ready, 1)}))
        lesson.leads()
        assert lesson.starts("abbruch", takes=1, seconds=2)["success"]
        lesson.hand.begins()
        assert lesson.ends() == ""
        data = led_arm.Dataset(environment, "abbruch")
        assert data.num_episodes == 5 and data.num_frames == 5 * 2 * led_arm.FPS
        record = dataset_sync.record_that_counts(Path(environment["EDUBOTICS_DATA_ROOT"]) / "anna" / "v1_studio_abbruch")
        assert dataset_sync.private_takes(record, range(5)) == [0, 1, 4]
        holds_what_was_done(lesson, data, [4])
        video = data.features["observation.images.scene"]["info"]
        assert (video["video.codec"], video["video.crf"], video["video.preset"]) == ("h264", 21, "veryfast")
