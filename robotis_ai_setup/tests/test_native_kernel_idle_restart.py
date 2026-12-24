# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The five minutes without a host go on across a restart (owner, D-20261223-idle-count-survives-restarts).

A board that restarts again and again used to begin its 300 s anew each time and held an arm nobody talks to for ever.
Now the moment of the last heartbeat outlives the restart, on a counter that runs through it. The fault that must be
impossible is the other one, an arm that falls EARLY: whatever stands in the two kept words, however far the counter's
oscillator is off (5 %) and however long it has run, the torque never goes before 300 s have passed since the last
heartbeat, the last ENERGISE or the power-on. ``Promises`` checks both on a whole board, ``Walk`` on thousands of lives
at random (``idle_walk.c``), ``Fences`` breaks each rule once. Most runs play the 300 s in 30 (``SHORT``).
"""

from __future__ import annotations

import ctypes
import os
import random
import re
import subprocess
import sys
import unittest
from unittest import mock

_HERE = os.path.dirname(os.path.abspath(__file__))
_NATIVE = os.path.abspath(os.path.join(_HERE, "..", "..", "native"))
for _p in (_HERE, os.path.join(_NATIVE, "protocol"), os.path.join(_NATIVE, "devboard"),
           os.path.join(_NATIVE, "firmware", "host")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import hostbuild  # noqa: E402
from edubotics_boardproto import arm_spec_gen as spec  # noqa: E402
from edubotics_devboard import feetech_sim as fs  # noqa: E402
from edubotics_devboard import softboard as S  # noqa: E402
from edubotics_devboard.rig import HOME, Rig  # noqa: E402

SECOND = 1_000_000
WHOLE = spec.T_IDLE_TORQUE_OFF_US // SECOND
PLAYED = 30
SHORT = ("generated/bp_arm_spec.h", "#define BP_T_IDLE_TORQUE_OFF_US 300000000",
         f"#define BP_T_IDLE_TORQUE_OFF_US {PLAYED * SECOND}")
IDLE = PLAYED * SECOND
BELIEVED = 0.95       # BP_IDLE_RTC_PCT
HZ = 150_000          # the RTC's oscillator as it is made, and its tick in µs · 2^19
TICK = round((1 << 19) * 1e6 / HZ)
POWER_ON, EXT, SW, PANIC, INT_WDT, TASK_WDT, WDT, DEEP_SLEEP, BROWN_OUT = range(1, 10)   # esp_reset_reason_t
CARRY = (SW, PANIC, INT_WDT, TASK_WDT, WDT)
ON = [1] * 6


def held_arm(**kw):
    """A board that starts at time 0 beside an arm that holds."""
    return Rig(fs.v1_arm(present=HOME, torque=True, gravity=False), trace=False, **kw)


def torque(r):
    return [r.bus.torque(sid) for sid in range(1, 7)]


def fell_after(r, seconds):
    """The simulated time from now until the arm lets go, or None when it still holds after ``seconds``."""
    begin = r.sb.clock.now_us
    while r.sb.clock.now_us - begin < seconds * SECOND:
        r.sb.advance(SECOND // 4)
        if torque(r) != ON:
            return (r.sb.clock.now_us - begin) / SECOND
    return None


# ── the promises, each a function of a core (with SHORT) that returns what is wrong ──
def goes_on_across_restarts(core, idle_s=PLAYED):
    """No host: limp after the idle time, however often the board restarts; never a moment before it, and later only by
    what the counter is not believed, and the first start's boot probe (its moment is kept after it)."""
    wrong = []
    for every_s in (1, idle_s - 1):
        r = held_arm(core=core)
        ran = restarts = 0
        while torque(r) == ON and ran < idle_s * 1.2:
            r.sb.advance(SECOND)
            ran += 1
            if torque(r) == ON and ran % every_s == 0:
                r.sb.reset(TASK_WDT)
                restarts += 1
        off = [w.t_us for w in r.bus.write_log if w.addr == 40 and w.data[0] == 0]
        fell = off[0] / SECOND if off else 1e9
        if not idle_s <= fell <= idle_s / BELIEVED + 0.3:
            wrong.append(f"restarts every {every_s} s: limp after {fell:.2f} s and {restarts} restarts")
        r.close()
    return wrong


def a_crash_loop_at_the_start_lets_go(core, idle_s=PLAYED):
    """The likeliest endless loop: a start of 450 ms, and dead in the second cycle, at once or after a second in which the
    board hung until the task watchdog. What the board does not run counts too."""
    wrong = []
    for hang_us, reason in ((0, PANIC), (SECOND, TASK_WDT)):
        with mock.patch.object(S, "BOOT_US", 450_000):
            r = held_arm(core=core)
            while torque(r) == ON and r.sb.clock.now_us < 2 * idle_s * SECOND:
                r.sb.advance(10_000)
                if torque(r) == ON:
                    r.sb.clock.advance(hang_us)
                    r.sb.reset(reason)
            fell = r.sb.clock.now_us / SECOND
            r.close()
        if not idle_s <= fell <= idle_s / BELIEVED + 2 * (0.5 + hang_us / SECOND):
            wrong.append(f"a loop with a hang of {hang_us / SECOND:.0f} s: limp after {fell:.1f} s")
    return wrong


def never_lets_go_of_a_host(core):
    """A host that speaks once in each life of a board that restarts again and again keeps its arm."""
    wrong = []
    for every_s, lives in ((3, 11), (PLAYED - 1, 3)):
        r = held_arm(core=core)
        for life in range(lives):
            r.h.hello(nonce=0x100 + life)
            r.h.heartbeat()
            r.sb.advance(every_s * SECOND)
            if torque(r) != ON:
                wrong.append(f"a heartbeat every {every_s} s: let go in life {life + 1}")
                break
            r.sb.reset(PANIC)
        r.close()
    return wrong


def by_reset(core):
    """20 of the 30 s without a host, then a reset: the count goes on after a restart that leaves the counter alone, and
    begins again after one that begins it at 0 (the RESET key is a power-on), whatever the words still say."""
    wrong = []
    for reason in range(0, 13):
        r = held_arm(core=core)
        r.sb.advance(20 * SECOND)
        r.sb.reset(reason)
        fell, want = fell_after(r, 32), 30 if reason in S.SYSTEM_RESETS else 11
        if fell is None or not want - 0.1 <= fell <= want + 0.4:
            wrong.append(f"reset reason {reason} after 20 s: let go after {fell} s, {want} expected")
        r.close()
    return wrong


def a_first_start_that_broke_off(core):
    """The words outlive a power-on (ESP32 TRM 7.1: no reset level clears the RAM). When its first start breaks off, the
    next one finds what the life before kept, after a software reset: no more counts than the time with power."""
    wrong = []
    for before_s in (0, 1, 29):
        r = held_arm(core=core)
        r.h.hello()
        r.sb.advance(before_s * SECOND)
        r.h.heartbeat()
        r.sb.advance(SECOND // 10)
        words = tuple(r.sb.idle_keep)
        r.sb.reset(POWER_ON)
        r.sb.idle_keep[:] = words
        r.sb.reset(SW)
        fell = fell_after(r, 33)
        if fell is None or fell < 29.5:
            wrong.append(f"a power-on whose first start broke off: let go after {fell} s")
        r.close()
    return wrong


def after_ten_hours_with_power(core):
    """Ten hours of heartbeats, and each start measures the oscillator a little differently: a time kept across restarts
    would jump by 1 % of ten hours. The arm falls 30 s after the last heartbeat, as ever."""
    wrong = []
    for next_hz in (HZ * 0.99, HZ * 1.01):
        r = held_arm(core=core)
        r.sb._rtc += 36_000 * HZ
        r.h.hello()
        r.h.heartbeat()
        r.sb.advance(5 * SECOND)
        r.sb.rtc_off, r.sb.rtc_hz = HZ / next_hz - 1.0, next_hz      # the same oscillator, measured otherwise
        r.sb.reset(PANIC)
        fell = fell_after(r, 32)
        if fell is None or not 24.9 <= fell <= 25.6:
            wrong.append(f"measured as {next_hz:.0f} Hz: let go after {fell} s, 25 expected")
        r.close()
    return wrong


def energise_counts(core):
    """An ENERGISE without a heartbeat begins the idle time, as without a restart; the restart keeps THAT count."""
    r = Rig(fs.v1_arm(present=HOME, gravity=False), trace=False, core=core)
    r.sb.advance(20 * SECOND)
    r.h.hello()
    result = r.do("ENERGISE")
    r.sb.advance(10 * SECOND)
    r.sb.reset(SW)
    fell = fell_after(r, 32)
    r.close()
    return [] if result == "ok" and fell is not None and 19.9 <= fell <= 20.8 else [
        f"ENERGISE {result}, a restart 10 s later: let go after {fell} s, 20 expected"]


def a_restart_writes_nothing(core):
    r = held_arm(core=core)
    r.sb.advance(10 * SECOND)
    mark = len(r.bus.write_log)
    r.sb.reset(TASK_WDT)
    r.sb.advance(SECOND)
    wrong = [] if len(r.bus.write_log) == mark else ["a restart wrote to the servos"]
    r.close()
    return wrong


def since(core, words, ticks, tick=TICK):
    """What the core makes of two words (µs; -1: nothing)."""
    lib = S.load_library(core=core)
    lib.bp_idle_since.restype = ctypes.c_int64
    lib.bp_idle_since.argtypes = [ctypes.POINTER(ctypes.c_uint32), ctypes.c_uint64, ctypes.c_uint32]
    return lib.bp_idle_since((ctypes.c_uint32 * 2)(*words), ticks, tick)


def written(core, ticks):
    """The two words the core writes at a moment."""
    lib = S.load_library(core=core)
    lib.bp_idle_keep.restype = None
    lib.bp_idle_keep.argtypes = [ctypes.POINTER(ctypes.c_uint32), ctypes.c_uint64]
    words = (ctypes.c_uint32 * 2)()
    lib.bp_idle_keep(words, ticks)
    return tuple(words)


def never_more_than_the_truth(core):
    """Any two moments of any age: never more than has passed, and no more than 5 % and two words less."""
    wrong = []
    rng = random.Random(3)
    moments = [(0, 0), (1023, 1024), (1, 1024), (1024, 1025), (2 ** 32 * 1024 - 1024, 2 ** 32 * 1024 + 3 * 1024)]
    moments += [(at, at + rng.randrange(0, 5_000_000)) for at in (rng.randrange(1 << rng.randrange(1, 42)) for _ in range(20_000))]
    for at, now in moments:
        true, got = (now - at) / HZ * 1e6, since(core, written(core, at), now)
        least = min(IDLE, true * BELIEVED - 2 * 1024 / HZ * 1e6)
        if got > min(true, IDLE) or (got < least and got != -1) or (got == -1 and true > 1024 / HZ * 1e6):
            wrong.append(f"{true} µs after tick {at}: {got} µs")
            break
    return wrong


LONG = 2 ** 40        # ticks: 85 days with power


def only_its_own_words_count(core):
    """Garbage, foreign and flipped words, and a write cut between its two words: nothing."""
    wrong = []
    rng = random.Random(1)
    patterns = [(a, b) for a in (0, 0xFFFFFFFF, 0xA5A5A5A5, 0x5A5A5A5A, 1, 0xEDB0B007) for b in
                (0, 0xFFFFFFFF, 0xA5A5A5A5, 0x5A5A5A5A, 1, 0xEDB0B007)]
    patterns += [(rng.getrandbits(30), rng.getrandbits(32)) for _ in range(20_000)]
    patterns += [(v, v) for v in range(0, 30_001, 97)] + [(v, v ^ 0xFFFFFFFF) for v in range(0, 30_001, 97)]
    for words in patterns:
        if since(core, words, LONG) != -1:
            wrong.append(f"garbage counted: {words[0]:#x} {words[1]:#x}")
            break
    for at in (0, 150_000, 2 ** 31):
        good = written(core, at)
        for bit in range(64):
            flipped = (good[0] ^ (1 << bit if bit < 32 else 0), good[1] ^ (1 << bit - 32 if bit >= 32 else 0))
            if since(core, flipped, LONG) != -1:
                wrong.append(f"a flipped bit {bit} counted")
                break
    for at in range(0, 5_000_000, 77_777):
        old, new = written(core, at), written(core, at + 7_500)
        if since(core, (new[0], old[1]), LONG) != -1 or since(core, (old[0], new[1]), LONG) != -1:
            wrong.append("a write cut in the middle counted")
            break
    return wrong


def another_images_words(core):
    """The first image that kept something kept the silence in ms, with a check of other constants (2026-12-23). Its words
    are no moment."""
    for ms in range(0, 300_001, 50):
        check = ((ms ^ 0x1D1E7A3B) * 2654435761 & 0xFFFFFFFF) ^ 0xB0A7D09E
        if since(core, (ms, check), LONG) != -1:
            return [f"{ms} ms of the older image counted"]
    return []


def a_counter_that_says_nothing(core):
    """It stands before the moment (it began again), it is beyond the word, or its tick was not measured: nothing."""
    wrong = []
    for at, now in ((1_500_000, 0), (1_500_000, 1_499_000), (2 ** 42, 2 ** 42 + 4_500_000), (2 ** 42 + 5_000, 4_500_000)):
        if since(core, written(core, at), now) != -1:
            wrong.append(f"tick {now} after tick {at} counted")
    for tick in (0, 1, TICK // 2, 3 * TICK, 0xFFFFFFFF):
        if since(core, written(core, 0), 1_500_000, tick) != -1:
            wrong.append(f"a tick of {tick / (1 << 19):.2f} µs was believed")
    return wrong


PROMISES = (goes_on_across_restarts, a_crash_loop_at_the_start_lets_go, never_lets_go_of_a_host, by_reset,
            a_first_start_that_broke_off, after_ten_hours_with_power, energise_counts, a_restart_writes_nothing,
            never_more_than_the_truth, only_its_own_words_count, another_images_words, a_counter_that_says_nothing)


class Promises(unittest.TestCase):
    def setUp(self):
        hostbuild.need_compiler(self)

    def test_every_promise_holds(self):
        core = hostbuild.core_with([SHORT])
        for promise in PROMISES:
            with self.subTest(promise=promise.__name__):
                self.assertEqual(promise(core), [])

    def test_the_five_minutes_whole_as_the_board_counts_them(self):
        self.assertEqual(goes_on_across_restarts(hostbuild.CORE, WHOLE), [])
        self.assertEqual(a_crash_loop_at_the_start_lets_go(hostbuild.CORE, WHOLE), [])

    def test_the_replay_of_a_trace_knows_the_kept_words_and_the_counter(self):
        r = Rig(fs.v1_arm(present=HOME, torque=True))
        r.sb.advance(2 * SECOND)
        r.sb.reset(PANIC)
        r.sb.advance(SECOND)
        rc, out, err = r.replay()
        self.assertEqual(rc, 0, out + err)
        r.close()


def walk(core, *, faster=0, differs=0, age_s=0, inside=0, seed=1, lives=3000):
    """``idle_walk``'s counts, by name."""
    out = subprocess.run([hostbuild.build_idle_walk(core), *map(str, (seed, lives, faster, differs, age_s, inside))],
                         capture_output=True, text=True, timeout=600)
    if out.returncode:
        raise AssertionError(out.stderr)
    return {key: int(value) for key, value in re.findall(r"(\w+)=(-?\d+)", out.stdout)}


class Walk(unittest.TestCase):
    """Lives at random (``idle_walk.c``): nothing the promises above did not think of lets the arm go early."""

    def setUp(self):
        hostbuild.need_compiler(self)

    def test_never_early_and_hardly_late(self):
        core = hostbuild.core_with([SHORT])
        for setting in ({}, {"faster": 50}, {"faster": -50}, {"faster": 40, "differs": 10}, {"faster": 50, "age_s": 36_000},
                        {"age_s": 338 * 86_400}, {"age_s": 340 * 86_400}):
            with self.subTest(**setting):
                got = walk(core, **setting)
                self.assertGreater(got["falls"], 80)
                self.assertEqual(got["early"], 0)
                if setting.get("age_s", 0) < 339 * 86_400:       # beyond it a restart begins the count at zero
                    slower = 1.0 + setting.get("faster", 0) / 1000
                    # 5 s: a hang of 1 s and starts that broke off, one after the other
                    self.assertLess(got["late_ms"], 1000 * (PLAYED / BELIEVED / slower - PLAYED + 5))

    def test_a_death_inside_a_cycle_loses_at_most_that_cycles_message(self):
        """What a HEARTBEAT or an ENERGISE moved is kept at the cycle's end. A board that dies in that very cycle keeps the
        moment before: the one gap, which the decision names."""
        core = hostbuild.core_with([SHORT])
        got = [walk(core, inside=1, seed=seed) for seed in (1, 2)]
        self.assertGreater(sum(g["falls"] for g in got), 80)
        self.assertEqual([g["early"] - g["named"] for g in got], [0, 0])


def walked_early(core):
    """The random walk as a promise, with an oscillator 5 % fast."""
    got = walk(core, faster=50)
    return [f"{got['early']} of {got['falls']} falls early"] if got["early"] else []


W, K = "watchdog.c", "kernel.c"
_NOT_VALID = "    if (check != idle_check(moment) || now < moment) return -1;\n"


class Fences(unittest.TestCase):
    """Each rule taken out of the core once: a promise breaks."""

    FAULTS = {
        "nothing is kept": ([(K, "    bp_idle_keep(k->hal->idle_keep, k->hal->rtc_ticks(k->hal->ctx));\n", "")],
                            goes_on_across_restarts),
        "what was kept is not read": ([(K, "idle >= 0 ? now_us(k) - idle : k->board->probed_at_us", "k->board->probed_at_us")],
                                      goes_on_across_restarts),
        "the moment of every cycle is kept": ([(K, "    if (reference == k->idle_reference) return;\n", "")],
                                              goes_on_across_restarts),
        "each start keeps a moment of its own": (
            [(K, "idle >= 0 ? bp_watch_reference(&k->watch) : INT64_MIN", "INT64_MIN")], goes_on_across_restarts),
        "a heartbeat does not count": (
            [(W, "    return w->energised_us > w->last_hb_us ? w->energised_us : w->last_hb_us;\n", "    return w->energised_us;\n")],
            never_lets_go_of_a_host),
        "an ENERGISE does not count": (
            [(W, "    return w->energised_us > w->last_hb_us ? w->energised_us : w->last_hb_us;\n", "    return w->last_hb_us;\n")],
            energise_counts),
        "the counter is believed to the last tick": ([(W, "* BP_IDLE_RTC_PCT / 100u", "* 1u")], walked_early),
        "the moment is rounded down": ([(W, "(rtc_ticks + UNIT - 1u) / UNIT", "rtc_ticks / UNIT")], never_more_than_the_truth),
        "a counter that began again wraps around": ([(W, _NOT_VALID, _NOT_VALID.replace(" || now < moment", ""))],
                                                    a_counter_that_says_nothing),
        "the word wraps around after 339 days": ([(W, " ^ (moment > UINT32_MAX)", "")], a_counter_that_says_nothing),
        "a tick nobody measured": ([(W, "    if (rtc_tick_q19 < TICK_Q19_MIN || rtc_tick_q19 > TICK_Q19_MAX) return -1;\n", "")],
                                   a_counter_that_says_nothing),
        "no check over the word": ([(W, _NOT_VALID, "    (void)check;\n    if (now < moment) return -1;\n")],
                                   only_its_own_words_count),
        "the check is the word itself": ([(W, "    return (word ^ 0x5EC0A3D1u) * 2654435761u ^ 0x3C97B24Fu;\n", "    return word;\n")],
                                         only_its_own_words_count),
        "the older image's check": ([(W, "(word ^ 0x5EC0A3D1u) * 2654435761u ^ 0x3C97B24Fu", "(word ^ 0x1D1E7A3Bu) * 2654435761u ^ 0xB0A7D09Eu")],
                                    another_images_words),
        "the arm is let go at the restart": ([(K, "    int64_t idle = bp_idle_since(", "    int64_t idle = BP_T_IDLE_TORQUE_OFF_US + 0 * bp_idle_since(")],
                                             by_reset),
    }

    def test_every_rule_is_needed(self):
        hostbuild.need_compiler(self)
        for name, (edits, promise) in self.FAULTS.items():
            with self.subTest(fault=name):
                self.assertNotEqual(promise(hostbuild.core_with([SHORT, *edits])), [])


if __name__ == "__main__":
    unittest.main()
