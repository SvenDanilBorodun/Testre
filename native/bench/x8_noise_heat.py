# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Bench X8: half an hour of motion at one ``Acceleration``: how loud, how warm (spec B, B17; appendix proofs §2.1; owner MD5).

The gate asks for teleoperation. There is no leader arm yet, so one recorded motion is sent as a leader's relay sends it, 100 rows
a second, for 30 minutes: the same rows on the image 50 and on the image 254, so the speeds are equal. What that does not show: a
student's own jerks, a grasp under load, and the noise of a real leader's readings in the goal.

A sound meter (a phone's will do) stands 60 cm from the middle of the arm's base, at its side, where the claw does not come; at the
same place in both runs. Type its level in dB(A) when the
script asks, before the motion and three times in it; the arm goes on meanwhile. Bars: at 254 at most 3 dB(A) louder than at 50,
the room's own noise taken off; no servo above 60 °C. The louder half of the question needs both runs; the second one judges it.
A servo above 60 °C has answered the question: the motion ends there and the arm goes home.

It counts beside that how often and for how long a servo did not answer (``silent_ms``): a gap of 40 to 300 ms may end a
motion for nothing (``arm_spec.SILENT_GOAL_TICKS``), and how many an hour a real cable has nobody knows.

    python native/bench/x8_noise_heat.py --bench --port COM5 --arm-serial V1-0001       (image bench-50, then bench-254)
"""

from __future__ import annotations

import argparse
import functools
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import b4_link_loss as b4  # noqa: E402
from lib import announce, hat_arm, hat_bars, hat_link, keyboard, moves, records  # noqa: E402
from lib.hat_arm import G, N, spec  # noqa: E402

GATE = "X8"
MINUTES = 30.0
CASES = ("quiet", "motion")
BAR_LOUDER_DB = 3.0
BAR_TEMPERATURE_C = 60               # RG-H1's bar (rg_h1_hold_home.BAR_TEMPERATURE_C)
READ_AT = (0.2, 0.55, 0.9)           # of the time
CLEAR_DB = 3.0                       # the arm must be this much louder than the room, or its own level is not known
CURRENT_MA = 6.5
HELD_UP_MOST = 0.1                   # of the rounds


def level(text):
    """dB(A) as typed, a comma or a point; None for anything that is no level."""
    try:
        value = float(text.strip().lower().replace("db(a)", "").replace("db", "").replace(",", "."))
    except ValueError:
        return None
    return value if 10.0 <= value <= 130.0 else None


def without_room(with_arm, room):
    """The arm's own level: the room's energy taken off. None when the arm does not stand out of the room."""
    if with_arm is None or room is None or with_arm - room < CLEAR_DB:
        return None
    return 10.0 * math.log10(10 ** (with_arm / 10.0) - 10 ** (room / 10.0))


def own_level(summary):
    motion, quiet = (summary["cases"].get(case, {}) for case in ("motion", "quiet"))
    said = sorted(motion.get("levels_db", ()))
    return without_room(said[len(said) // 2] if said else None, quiet.get("room_db"))


def compare(this, other):
    """({numbers}, [failures], why it cannot be said) of the run at 254 beside the one at 50; both summaries."""
    loud, quiet = own_level(this), own_level(other)
    if loud is None or quiet is None:
        return {}, [], "the arm is hardly louder than the room, or a level is missing: the noise cannot be compared"
    out = {"at_254_db": round(loud, 1), "at_50_db": round(quiet, 1), "louder_by_db": round(loud - quiet, 1)}
    return out, [f"{out['louder_by_db']} dB(A) louder than at 50, {BAR_LOUDER_DB:.0f} is the most"] \
        if loud - quiet > BAR_LOUDER_DB else [], None


def servo_numbers(healths):
    """Per servo the highest temperature and current (mA), the lowest voltage, and the flags seen; HEALTH messages."""
    out = {}
    for j in range(N):
        seen = [h["servos"][j] for h in healths]
        out[str(j + 1)] = {"max_temperature_c": max(s["temp_c"] for s in seen),
                           "max_current_ma": round(max(s["current_raw"] & 0x7FFF for s in seen) * CURRENT_MA),
                           "min_voltage_dv": min(s["voltage_dv"] for s in seen),
                           "status": sorted({s["status"] for s in seen if s["status"]})}
    return out


def tells(case):
    return "the arm stands still at HOME" if case == "quiet" else f"every joint swings; {announce.claw(hat_arm.replay_points())}"


def announcement(args):
    return announce.Announcement(f"It stands at HOME while you read the meter; then, after a question of its own, every joint swings for {args.minutes:.0f} minutes "
                                 f"without a break. The sound meter stands {announce.MICROPHONE_CM} cm from the middle of the base, at the side.",
                                 announce.claw(hat_arm.replay_points()), announce.BOARD, "x8")


def run(arm, args, started_at, ask=keyboard.ask, lines=keyboard.SILENT, script=__file__):
    ack = arm.connect()
    arm.say(hat_link.describe_hello(ack))
    hat_arm.need_image(arm)
    register, tracker = hat_arm.acceleration_of(ack), hat_arm.tracker_of(ack)
    if register not in (50, 254):
        raise hat_arm.BenchStop(f"X8 compares the images 50 and 254, the board runs {hat_arm.image_of(ack)}")
    arm.compare_clocks()
    ask = arm.asks(ask)
    arm.stand(ask, announcement(args))
    seconds = args.minutes * 60.0
    warm_rows = []

    def quiet():
        question = f"Before it moves: the sound meter stands {announce.MICROPHONE_CM} cm from the middle of its base, at the side: type its level in dB(A): "
        said = level(ask(question))
        while said is None:
            said = level(ask(f"That is no level between 10 and 130 dB(A). {question}"))
        arm.typed(ask, announce.again(f"Every joint swings now for {args.minutes:.0f} minutes; type the level while it moves, when you are asked.", "swing"))
        return {"room_db": said}, [], []

    def motion():
        healths, levels, typed, failures, silent_ms, held_up = [], [], [], [], [], 0
        asked, rounds, done = 0, 0, False
        begin = arm.clock.now()
        speeds = b4.speeds_of("replay")
        while not done and arm.clock.now() - begin < seconds:
            arm.must("MODE", mode=G.MODE_TELEOP, reserved=0)
            arm.heard.clear()             # half an hour of STATEs does not fit in a small laptop
            arm.sent.clear()
            arm.rows = hat_arm.stream_rows(hat_arm.REPLAY_S, arm.clock.now(), teleop=True)
            arm.run(hat_arm.REPLAY_S)
            states = moves.moving(arm.named("STATE"))
            silent_ms += moves.silences(arm.named("STATE"))
            arm.do("MODE", mode=G.MODE_HOLD, reserved=0)
            _numbers, found = hat_bars.follow_failures(states, speeds, register, arm.bars)
            if moves.latched(states):
                found.append(f"a latch: {hat_arm.latches(moves.latched(states))}")
            why = arm.held_up(found=found)
            if why is None:
                failures += [f"round {rounds + 1}: {f}" for f in found]
            else:                         # half an hour is not run again for one round: it was as loud and as warm, only how the joints followed is not judged
                held_up += 1
                arm.say(f"  round {rounds + 1}: {why}; how the joints followed in it is not judged")
                if held_up > HELD_UP_MOST * seconds / hat_arm.REPLAY_S:
                    raise hat_arm.Uneven(f"in {held_up} of {rounds + 1} rounds, the last time so: {why}")
                arm.clear_latches()
                arm.glide_home()
            now = arm.named("HEALTH")
            healths += now[-1:]
            warmest = max(range(N), key=lambda j: now[-1]["servos"][j]["temp_c"])
            t_s = arm.clock.now() - begin
            warm_rows.append([register, round(t_s, 1)] + [s[k] for s in now[-1]["servos"] for k in ("temp_c", "current_raw", "voltage_dv")])
            rounds += 1
            if rounds % 4 == 0:
                arm.say(f"  {t_s / 60:4.1f} of {args.minutes:.0f} min, the warmest is servo {warmest + 1} at "
                        f"{now[-1]['servos'][warmest]['temp_c']} °C")
            if asked < len(READ_AT) and t_s >= READ_AT[asked] * seconds:
                asked += 1
                arm.say(f"  now type the sound meter's level in dB(A) and Enter ({asked} of {len(READ_AT)}); the arm goes on")
            for at, text in lines.drain():
                typed.append([at, text])
                if level(text) is not None:
                    levels.append(level(text))
                    arm.say(f"  noted: {level(text)} dB(A)")
            if now[-1]["servos"][warmest]["temp_c"] > BAR_TEMPERATURE_C:
                failures.append(f"servo {warmest + 1} is at {now[-1]['servos'][warmest]['temp_c']} °C after {t_s / 60:.1f} min, "
                                f"{BAR_TEMPERATURE_C} is the most")
                done = True
            if len(failures) >= 5:        # the arm does not follow: half an hour of it says no more
                done = True
        numbers = {"minutes": round((arm.clock.now() - begin) / 60, 1), "rounds": rounds, "rounds_held_up": held_up, "levels_db": levels, "typed": typed,
                   "silent_ms": silent_ms, "servos": servo_numbers(healths), "first_temperatures_c": [s["temp_c"] for s in healths[0]["servos"]]}
        arm.heard.clear()                 # its rounds are judged one by one
        if not levels and not failures:
            raise hat_arm.NotDone("nobody typed a sound level while the arm moved")
        return numbers, failures, []

    def finish(summary, _rows):
        summary["noise"] = "the other run is missing: the noise is not judged yet"
        if register == 254:
            before = records.newest(records.load(args.records_dir), GATE, args.arm_serial, acceleration=50)
            if before is not None:
                numbers, failures, why = compare(summary, before["summary"])
                summary.update(noise=why or numbers, compared_with=before["record_id"])
                summary["failures"] += failures
                if why:
                    summary["not_run"]["noise"] = why

    def judged(summary, every_case):
        word = hat_arm.verdict_of(summary, every_case)
        return "no_bar" if word == "pass" and isinstance(summary["noise"], str) else word

    word, summary = hat_arm.cases_run(
        GATE, script, arm, args, started_at, ask, cases=CASES, every_case=CASES, tells=tells,
        one=lambda case: quiet() if case == "quiet" else motion(), between=lambda: (arm.clear_latches(), arm.glide_home()),
        finish=finish, judge=judged,
        tables=lambda _rows: {"warmth": (["acceleration", "t_s"] + [f"{what}_id{sid}" for sid in spec.SERVO_IDS
                                                                    for what in ("temperature_c", "current_raw", "voltage_dv")], warm_rows)},
        parameters=dict(parameters(args), acceleration=register, tracker=tracker),
        bar={"louder_db": BAR_LOUDER_DB, "temperature_c": BAR_TEMPERATURE_C})
    arm.say(f"noise: {summary['noise']}")
    arm.finish_session(ask)
    return word


def parameters(args):
    return {"minutes": args.minutes, "microphone_cm": announce.MICROPHONE_CM, "motion": "hat_arm.replay_pose, 100 rows a second"}


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    hat_arm.add_arguments(ap)
    ap.add_argument("--minutes", type=float, default=MINUTES)
    return ap.parse_args(argv)


def main(argv=None, opener=None):
    args = parse_args(argv)
    if args.bench:
        keyboard.KEYBOARD.listen()       # the levels are typed while the arm moves
    return hat_arm.main(functools.partial(run, lines=keyboard.KEYBOARD), args, GATE, __file__, parameters(args), opener)


if __name__ == "__main__":
    sys.exit(main())
