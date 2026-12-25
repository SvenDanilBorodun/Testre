# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The whole chain once (spec B meets spec C): the app's page, station, robot tier and arm link, each the product's own process;
a serial line the system carries; the board's real firmware image under QEMU; simulated servos on its bus. One short lesson.

Everywhere else one of these is a stand-in: the soft board is the firmware's core without its two tasks, ``qemu_board.py``'s host
is a script. Here nobody stands in for anybody but the chip, the servos and the leader's hand. What a test's name says is what it
ran on (``emulated_board``): ``as_shipped`` the image byte for byte, whose BOOT key this emulator holds down, so it never moves;
``with_the_key_s_hook`` the same sources, able to move, whose key is a word and whose five minutes are 20 s.

**What the board did is read from the board and its servos, never from this computer's clock.** An order is read off the
container's one clock, in which a cause stands before its effect; a duration off ``board_us``. A wait here is only patience.

**A step is begun again only when a witness speaks** (``chain_rig.Chain.excuse``), twice at most, on a new board: the
emulator's, for what late servos do to a board; Linux' count of how long a process of ours stood ready and did not run. Nobody
speaks for a wrong order (``Chain.fact``).

It runs where the images are: ci.yml's ``firmware-build``, or a workstation with Docker after ``native/firmware/hat_a/build.sh
--variant prod --scratch-key --qemu-board``: ``EDUBOTICS_FIRMWARE_IMAGES=1 python -m pytest native/tests/test_whole_chain.py``.

Not here: the firmware update through the app, whose place is right before the end of the environment, once the board updates are
in; a teleoperation from the page (C5-02): the leader leads over the arm link's own client; a program (it needs the calibrated
tower): the page moves the arm by hand control and plays a recording back, which take a program's way to the board. And never shown
by any emulator: the servo's friction and load, the USB chip, a brown-out, a chip that restarts by itself."""

from __future__ import annotations

from pathlib import Path
import re
import sys
import threading
import time

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import family  # noqa: E402
from chain_rig import ALL, LIES, Fact, step  # noqa: E402
from emulated_board import KEY_DOWN, LATCH, LINK_OK, ticks  # noqa: E402
from edubotics_boardproto import arm_spec_gen as spec  # noqa: E402
from edubotics_boardproto import texts_de  # noqa: E402
from edubotics_station import arm_watch  # noqa: E402
from edubotics_station import texts_de as station_de  # noqa: E402
from test_robot_tier_boot import product_python  # noqa: E402,F401

pytestmark = pytest.mark.firmware
HOME = ticks((0.0, 0.64, 0.64, 0.0, 0.0, 0.9))
TICKS_PER_RAD = 1 / spec.RAD_PER_TICK
HELD = 16                        # ticks: a torque-on takes the goal from where the joint stands, which hangs a little behind it
IDLE_US = 20_000_000             # of the hooked image (``fwbuild.HOOKED_IDLE_US``)
ALONE, CUT_OFF = station_de.ARM_DE[arm_watch.ALONE], station_de.ARM_DE[arm_watch.CUT_OFF]


@pytest.fixture(autouse=True)
def nobody_is_left(tmp_path):
    yield
    family.nobody_is_left(tmp_path)


def goals(states: list) -> list:
    return [fields["goal"] for _, fields in states]


def last_change(states: list) -> int:
    """The board's time of the first STATE after which no goal is another one."""
    return next((after["board_us"] for (_, before), (_, after) in zip(reversed(states[:-1]), reversed(states))
                 if before["goal"] != after["goal"]), states[0][1]["board_us"])


def moved(states: list, since=ticks(LIES)) -> int:
    """How far from there the arm was ever sent, in ticks of the joint that went furthest."""
    return max(abs(a - b) for goal in goals(states) for a, b in zip(goal, since))


@step("shipped")
def test_as_shipped_the_arm_is_found_and_comes_under_power_where_it_lies(chain):
    """The key is down: nobody switches the arm on but the student, and nothing at all moves it, which the page says in German. And
    its readings reach the page."""
    board, page = chain.board, chain.starts(comes_under_power=False)
    page.subscribes("/joint_states", "sensor_msgs/msg/JointState")
    chain.until(lambda: len(page.heard.get("/joint_states", [])) > 300, "three seconds of readings on the page")
    stamps = [message["header"]["stamp"] for message in page.heard["/joint_states"]]
    span_s = stamps[-1]["sec"] - stamps[0]["sec"] + (stamps[-1]["nanosec"] - stamps[0]["nanosec"]) / 1e9
    assert len(stamps) >= 80 * span_s, f"{len(stamps)} readings on the page of {span_s:.1f} s by the board's clock"
    chain.fact(board.count()["writes"] == 0, "somebody wrote to a servo before anybody asked", board.written(0)[:3])
    assert chain.state()["flags"] & KEY_DOWN

    assert chain.does("/v1/set_torque", data=True)["success"]
    asked, beaten = chain.heard("ENERGISE")[0][0], chain.heard("HEARTBEAT")[0][0]
    chain.fact(beaten < asked < board.written(0)[0][0], "held, then asked for, then under power")
    chain.fact([board.ask_bus("torque", sid) for sid in spec.SERVO_IDS] == [1] * 6)
    page.call("/edubotics/activate")
    assert page.state("failed")["message"] == texts_de.sentence("stop_key_held")
    chain.fact(moved(chain.states()) <= 2, "it was sent somewhere", moved(chain.states()))


@step("shipped")
def test_as_shipped_a_cable_out_and_in_and_the_end_of_the_environment(chain):
    chain.starts(comes_under_power=False)
    board, station = chain.board, chain.station
    assert chain.does("/v1/set_torque", data=True)["success"]
    station.says("")
    chain.line.pull()
    station.says(CUT_OFF)
    chain.fact(chain.state()["torque_mask"] == ALL, "the board holds the arm, for minutes")
    chain.line.plug()
    station.says("")
    station.stop()
    station.says(ALONE)
    ended = [line for line in station.output if re.search(r"(arm link|robot tier) \(process \d+\) ended with code 0", line)]
    assert len(ended) == 2, ended
    last, quiet = chain.heard("HEARTBEAT")[-1][0], board.count()["heard"]
    chain.until(lambda: chain.state()["board_us"] > chain.board_us(last) + 2_000_000, "two seconds of the board later")
    chain.fact(not chain.heard("HEARTBEAT", since=quiet), "a heartbeat of an environment that has ended")
    chain.fact(chain.state()["torque_mask"] == ALL, "nobody let go of it")
    chain.fact(moved(chain.states()) <= 2, "it was sent nowhere")


HOOKED = step("hooked")


@HOOKED
def test_with_the_key_s_hook_an_activation_brings_the_arm_home(chain):
    page = chain.starts()
    chain.fact(moved(chain.states()) <= 2, "it moved before anybody pressed", moved(chain.states()))
    assert page.state("idle")
    pressed = chain.board.count()
    chain.activates()
    way, *_, (_, _, path) = chain.heard("TRAJ", since=pressed["heard"])
    chain.fact(chain.powered_since()[0][0] < way[0], "the torque, then the way")
    chain.fact(moved([state for state in chain.states() if state[0] < way[0]]) <= 2, "it set out before it was told to")
    chain.fact(chain.state()["goal"] == HOME == path["points"][-1]["tick"], chain.state()["goal"])
    chain.fact(max(abs(tick - home) for tick, home in zip(chain.stands(), HOME)) <= 8, "the servos themselves", chain.stands())


@HOOKED
def test_with_the_key_s_hook_the_page_moves_a_joint_and_stops_it(chain):
    """The way of every program: rows on the rail, a second of them at a time."""
    page = chain.starts()
    chain.activates()
    before = chain.board.count()
    assert chain.does("/workshop/jog", mode="joint", index=0, delta=0.4, duration_s=2.0)["success"]
    there = ticks((0.4, 0.64, 0.64, 0.0, 0.0, 0.9))
    way = [goal[0] for goal in goals(chain.states(before["frames"]))]
    chain.fact(abs(way[-1] - there[0]) <= 2 and abs(chain.stands()[0] - there[0]) <= 8, "it is there", way[-1], there)
    steps = [after - before for before, after in zip(way, way[1:])]
    chain.fact(all(step * (there[0] - HOME[0]) >= 0 for step in steps) and max(map(abs, steps)) <= 4 * 0.4 / 200 * TICKS_PER_RAD,
               "in one go, without a jump", max(map(abs, steps)))

    jog = chain.jogs(-1.2, 4.0)
    assert chain.does("/workshop/hand_guide", enabled=False)["success"]
    assert page.answered(jog)["message"] == "Bewegung abgebrochen."
    stands, halted = chain.state()["goal"], chain.board.count()["frames"]
    chain.lasts(2.0)
    chain.fact(all(goal == stands for goal in goals(chain.states(halted))), "it went on after its end")
    chain.fact(0 < there[0] - stands[0] < 1.1 * TICKS_PER_RAD, "somewhere on its way", stands[0])


@HOOKED
def test_with_the_key_s_hook_the_key_stops_a_motion_and_only_an_activation_frees_the_arm(chain):
    page = chain.starts()
    chain.activates()
    before = chain.board.count()
    jog = chain.jogs(1.2, 4.0)
    chain.board.hook("k1")
    chain.happens("stop_done", before["frames"])
    states = chain.states(before["frames"])
    pressed = next(k for k, (_, fields) in enumerate(states) if fields["latch_mask"] & LATCH["stop_key"])
    way = goals(states[pressed - 5:pressed + 1])
    ticks_s = max(abs(after - before) for one, next_ in zip(way, way[1:]) for before, after in zip(one, next_)) * 100
    ran_on, needs = last_change(states) - states[pressed][1]["board_us"], ticks_s / spec.A_STOP_TICKS_S2 * 1e6
    chain.fact(ticks_s > 50, "it was on its way, ticks a second", ticks_s)
    chain.fact(0 <= ran_on <= needs + 50_000, "µs it ran on after the key, and what its speed needs", ran_on, needs)
    page.answered(jog)
    assert page.state("failed")["message"] == texts_de.sentence("stop_key")
    assert texts_de.sentence("stop_key") in page.notices()
    stands, halted = chain.state()["goal"], chain.board.count()
    chain.does("/workshop/jog", mode="joint", index=0, delta=0.2, duration_s=1.0)
    page.call("/edubotics/activate")
    assert page.state("failed")["message"] == texts_de.sentence("stop_key_held"), "the key is still down"
    chain.board.hook("k0")
    chain.until(lambda: not chain.state()["flags"] & KEY_DOWN, "the key is up")
    chain.does("/workshop/jog", mode="joint", index=0, delta=0.2, duration_s=1.0)
    chain.fact(moved(chain.states(halted["frames"]), stands) <= HELD, "it moved though nobody had freed it")
    chain.activates()
    chain.fact(chain.state()["goal"] == HOME, chain.state()["goal"])


@HOOKED
def test_with_the_key_s_hook_a_cable_pulled_in_a_motion_stops_the_arm_until_the_next_activation(chain):
    page = chain.starts()
    before = chain.board.count()
    assert chain.does("/edubotics/activate")["success"]
    chain.until(lambda: chain.state()["goal"][0] < ticks(LIES)[0] - 40, "it is on its way home, three seconds long")
    chain.line.pull()
    lost = chain.happens("link_lost", before["frames"])
    chain.happens("stop_done", before["frames"])
    last_beat = chain.board_us(chain.heard("HEARTBEAT")[-1][0])
    chain.fact(lost - last_beat >= spec.T_LINK_US, "it gave up on a link that was still there", lost - last_beat)
    assert lost - last_beat <= spec.T_LINK_US + 100_000, lost - last_beat
    chain.station.says(CUT_OFF)
    stands, halted = chain.state()["goal"], chain.board.count()
    chain.fact(stands != HOME and chain.state()["torque_mask"] == ALL, stands)
    chain.line.plug()
    chain.station.says("")
    assert page.state("failed")["message"]
    chain.does("/workshop/jog", mode="joint", index=0, delta=0.2, duration_s=1.0)
    chain.fact(moved(chain.states(halted["frames"]), stands) <= HELD, "it moved though nobody had freed it")
    chain.activates()
    chain.fact(chain.state()["goal"] == HOME, chain.state()["goal"])


# Here comes the firmware update through the app (every piece answered, the new build and ``boot_id``, the arm held and never sent
# anywhere, a wrong signature refused), once the board updates are in main.


@HOOKED
def test_with_the_key_s_hook_the_arm_lets_go_by_itself_after_the_environment_has_ended(chain):
    """After 20 s in this image, five minutes in the shipped one: the same sources, but for that number."""
    chain.starts()
    chain.station.stop()
    chain.station.says(ALONE)
    last_beat = chain.board_us(chain.heard("HEARTBEAT")[-1][0])
    let_go = chain.happens("idle_torque_off", 0)
    chain.fact(let_go - last_beat >= IDLE_US, "it let go too early", let_go - last_beat)
    assert let_go - last_beat <= IDLE_US + 200_000, let_go - last_beat
    chain.fact([chain.board.ask_bus("torque", sid) for sid in spec.SERVO_IDS] == [0] * 6)


INTERRUPTED = pytest.mark.xfail(strict=True, raises=Fact, reason=(
    "an interrupted motion goes on by itself, with a jump as long as the way that was missed (found here, 2026-12-25). The board latches "
    "only what still moves after a second without a heartbeat, and the node's rows come in pieces of one second. "
    "fix/interrupted-motion-ends repairs it; then this mark goes"))


@INTERRUPTED
@HOOKED
def test_with_the_key_s_hook_a_playback_is_over_once_the_cable_was_out(chain):
    """0.3 s are enough: the arm is found again seconds later. Nobody pressed anything, so nothing may move it."""
    chain.starts()
    chain.activates()
    chain.plays()
    chain.line.pull()
    time.sleep(0.3)
    heard = chain.board.count()["heard"]
    chain.line.plug()
    chain.until(lambda: chain.heard("HEARTBEAT", since=heard), "found again")
    nothing_moves_it(chain)


@INTERRUPTED
@HOOKED
def test_with_the_key_s_hook_a_playback_is_over_once_the_servo_bus_was_silent(chain):
    """A plug of the servos' cable that is loose for a moment. This latch goes by itself."""
    chain.starts()
    chain.activates()
    chain.plays()
    before = chain.board.count()["frames"]
    for sid in spec.SERVO_IDS:
        chain.board.ask_bus("set_silent", sid, True)
    chain.happens("bus_fault_latched", before)
    for sid in spec.SERVO_IDS:
        chain.board.ask_bus("set_silent", sid, False)
    chain.happens("bus_ok", before)
    nothing_moves_it(chain)


@INTERRUPTED
@HOOKED
def test_with_the_key_s_hook_an_activation_in_a_playback_brings_the_arm_home_and_nothing_takes_it_away(chain):
    """Or it is refused, and the playback goes on as if nobody had pressed."""
    page = chain.starts()
    chain.activates()
    chain.plays()
    before = chain.board.count()["frames"]
    if page.call("/edubotics/activate")["success"]:
        chain.until(lambda: page.cards()[-1]["state"] != "activating", "the activation's end")
        chain.lasts(2.0)
        chain.fact(chain.state()["goal"] == HOME, "it is somewhere else", chain.state()["goal"], page.cards()[-1]["message"])
    else:
        chain.lasts(3.0)
    way = goals(chain.states(before))
    jump = max(abs(after[0] - before[0]) for before, after in zip(way, way[1:]))
    chain.fact(jump <= 20, "it jumped, ticks in one cycle", jump)


def nothing_moves_it(chain) -> None:
    """Six seconds of the board, in which a playback has sent six more pieces."""
    begins, stands = chain.board.count()["frames"], chain.state()["goal"]
    chain.lasts(6.0)
    states = chain.states(begins)
    chain.fact(moved(states, stands) <= HELD, "it went on by itself, so many ticks", moved(states, stands),
               "the largest step in one cycle", max(abs(b[0] - a[0]) for a, b in zip(goals(states), goals(states)[1:])))


@HOOKED
def test_with_the_key_s_hook_a_joint_turned_while_the_arm_link_stood_still_gets_no_torque(chain):
    """What the servo would do is turn it back through half a circle. The readings of before lie in the port and in the pipe, and the
    look before the torque must not take the first of them for how the arm stands now."""
    page = chain.starts()
    assert chain.does("/v1/set_torque", data=False)["success"]
    chain.line.pull()                                        # else it is in the student's own hand, and nobody looks (owner)
    chain.station.says("")                                   # a limp arm, so nothing to warn of
    chain.until(lambda: not chain.state()["flags"] & LINK_OK, "the board misses the app")
    chain.line.plug()
    chain.until(lambda: chain.state()["flags"] & LINK_OK, "found again")
    for stood_s in (0.15, 0.35):
        chain.lasts(1.5)                                     # the board's clock is learnt anew
        arm_link, before = chain.process("edubotics_armlink"), chain.board.count()
        arm_link.suspend()
        time.sleep(stood_s)
        chain.board.turn(2, 50)
        press = page.ask("/v1/set_torque", data=True)
        time.sleep(0.05)
        assert arm_link.status() == "stopped", "it did stand still"
        arm_link.resume()
        said = page.answered(press)
        chain.lasts(0.5)
        chain.fact(chain.powered_since(before["writes"]) == [], "a servo got power", said)
        chain.fact(not chain.heard("ENERGISE", since=before["heard"]), "the board was asked", said)
        assert not said["success"] and "2" in said["message"], said
        chain.board.turn(2, ticks(LIES)[1])


@HOOKED
def test_with_the_key_s_hook_a_leader_turned_while_the_arm_link_stood_still_makes_no_step(chain):
    """The start of a teleoperation, over the arm link's own client: wherever in it the arm link stands still, the arm never begins
    farther from where it stands than the start allows (owner, ``D-20261224-first-step-of-a-teleop-start``). And then the leader
    leads: what the arm is told is what the leader showed, in that order."""
    import psutil

    link = chain.with_a_leader()
    arm_link, by, taken_back = psutil.Process(link.child.process.pid), 0.8, 0
    for tried in range(40):
        assert link.client.teleop_prepare().result.ok
        stands, before = chain.state()["goal"], chain.board.count()

        def meanwhile(delay_s=0.002 * (tried % 8)):
            time.sleep(delay_s)
            arm_link.suspend()
            time.sleep(0.02)
            chain.lead(0, by)
            time.sleep(0.4)
            arm_link.resume()
        somebody = threading.Thread(target=meanwhile)
        somebody.start()
        answer = link.client.teleop_on()
        somebody.join()
        chain.lasts(0.2)
        first = chain.heard("SETPOINT", since=before["heard"])[:1]
        far = max((abs(a - b) for _, _, sent in first for a, b in zip(sent["tick"], stands)), default=0) / TICKS_PER_RAD
        chain.fact(far <= 0.301, "the first place the arm was sent to, rad away", round(far, 3), answer)
        if answer.ok:
            chain.lasts(0.6)                                 # it follows, and what comes later is executed as it is
            assert link.client.teleop_off().ok
            by = -by
        else:
            taken_back += bool(chain.heard("MODE", since=before["heard"]))
            chain.fact(chain.state()["latch_mask"] == 0, "the next start finds a latch", answer)
            chain.lead(0, -by)
        chain.lasts(0.2)
        if taken_back == 3:
            break
    assert taken_back == 3, "the stand-still did not fall into the start often enough"

    assert link.client.teleop_prepare().result.ok and link.client.teleop_on().ok
    before = chain.board.count()
    for _ in range(50):
        chain.lead(0, -0.2 * by / 50)
        time.sleep(0.02)
    chain.lasts(0.3)
    sent = [fields for _, _, fields in chain.heard("SETPOINT", since=before["heard"])]
    chain.fact(all((after["seq"] - one["seq"]) % 65536 == 1 for one, after in zip(sent, sent[1:])), "one got lost on the way")
    way, at = goals(chain.states(before["frames"]))[2:], 0   # the first two may be from before
    for goal in way:                                         # each is a reading of the leader's, and none before the one before
        at = next((k for k in range(at, len(sent)) if sent[k]["tick"] == goal), None)
        chain.fact(at is not None, "a goal that nobody sent, or out of its order", goal)
    chain.fact(abs(way[-1][0] - way[0][0]) > 100, "the arm did follow", way[0], way[-1])
    assert link.client.teleop_off().ok


@pytest.mark.xfail(strict=True, raises=Fact, reason=(
    "the board's torque_mask is what it switched on itself, and the bridge believes it. HEALTH has each servo's own word; "
    "fix/bridge-believes-the-servos takes that, then this mark goes"))
@HOOKED
def test_with_the_key_s_hook_a_servo_that_is_stiff_behind_the_board_s_back_is_no_limp_arm(chain):
    """Another program had the servos, or one came back stiff: the page says that nobody has to hold the arm, and a hand takes it."""
    chain.starts()
    assert chain.does("/v1/set_torque", data=False)["success"]
    chain.until(lambda: chain.station.status()["arm"]["torqued"] is False, "limp, and the page knows")
    chain.board.ask_servo(3, "poke", 40, 1)
    chain.lasts(3.0)                                         # HEALTH asks each servo several times
    chain.fact(chain.station.status()["arm"]["torqued"] is not False, "limp, says the page, and servo 3 is stiff")
