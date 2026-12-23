# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The five minutes without a host go on across a restart (owner, D-20261223-idle-count-survives-restarts).

A board that restarts again and again used to begin its 300 s anew each time and held an arm nobody talks to for ever.
Now the idle time outlives the restart in two words. The fault that must be impossible is the other one, an arm that
falls EARLY: whatever stands in those words, the torque never goes before 300 s have passed since the last heartbeat,
the last ENERGISE or the power-on. ``Promises`` checks both on a whole board, ``Fences`` breaks each rule once. Most
runs play the 300 s in 30 (``SHORT``), one plays them whole.
"""

from __future__ import annotations

import ctypes
import os
import random
import sys
import unittest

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
POWER_ON, EXT, SW, PANIC, INT_WDT, TASK_WDT, WDT, DEEP_SLEEP, BROWN_OUT = range(1, 10)   # esp_reset_reason_t
CARRY = (SW, PANIC, INT_WDT, TASK_WDT, WDT)
ON, OFF = [1] * 6, [0] * 6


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
    what a restart does not count, the way from its last cycle to its first tick (30 ms here)."""
    wrong = []
    for every_s in (1, idle_s - 1):
        r = held_arm(core=core)
        ran = restarts = 0
        while torque(r) == ON and ran < idle_s + 20:
            r.sb.advance(SECOND)
            ran += 1
            if torque(r) == ON and ran % every_s == 0:
                r.sb.reset(TASK_WDT)
                restarts += 1
        off = [w.t_us for w in r.bus.write_log if w.addr == 40 and w.data[0] == 0]
        fell = off[0] / SECOND if off else 1e9
        if not idle_s <= fell <= idle_s + 0.1 + restarts * (S.BOOT_US + S.TICK_US) / SECOND:
            wrong.append(f"restarts every {every_s} s: limp after {fell:.2f} s and {restarts} restarts")
        r.close()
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


def silent_for(r, seconds, core):
    """The board as after ``seconds`` without a host, without running them."""
    r.sb.idle_keep[:] = written(core, seconds * SECOND)
    r.sb._powered_at -= seconds * SECOND


def by_reset_reason(core):
    """20 of the 30 s without a host, then a reset: the count goes on after a restart the chip's memory outlives for certain, and
    begins again after a power-on (the RESET key is one) and a brown-out."""
    wrong = []
    for reason in range(0, 13):
        r = held_arm(core=core)
        silent_for(r, 20, core)
        r.sb.reset(reason)
        fell, want = fell_after(r, 32), 10 if reason in CARRY else 30
        if fell is None or abs(fell - want) > 0.5:
            wrong.append(f"reset reason {reason} after 20 s: let go after {fell} s, {want} expected")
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
    return [] if result == "ok" and fell is not None and abs(fell - 20) < 0.5 else [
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


def kept(core, words, reason, power_us):
    """What the core makes of two words (µs)."""
    lib = S.load_library(core=core)
    lib.bp_idle_kept.restype = ctypes.c_int64
    lib.bp_idle_kept.argtypes = [ctypes.POINTER(ctypes.c_uint32), ctypes.c_uint32, ctypes.c_int64]
    return lib.bp_idle_kept(None if words is None else (ctypes.c_uint32 * 2)(*words), reason, power_us)


def written(core, idle_us):
    """The two words the core writes for an idle time."""
    lib = S.load_library(core=core)
    lib.bp_idle_keep.restype = None
    lib.bp_idle_keep.argtypes = [ctypes.POINTER(ctypes.c_uint32), ctypes.c_int64]
    words = (ctypes.c_uint32 * 2)()
    lib.bp_idle_keep(words, idle_us)
    return tuple(words)


LONG = 10 ** 12       # a board that has had power for eleven days


def only_its_own_words_count(core):
    """Garbage, foreign and flipped words, and a write cut between its two words: zero."""
    wrong = []
    for us in (0, 999, 1_000, 12_345_678, IDLE):
        if kept(core, written(core, us), SW, LONG) != us // 1000 * 1000:
            wrong.append(f"{us} µs did not come back")
    if kept(core, written(core, 10 * IDLE), SW, LONG) != IDLE or kept(core, written(core, -5), SW, LONG) != 0:
        wrong.append("an idle time outside its range was written")
    rng = random.Random(1)
    patterns = [(a, b) for a in (0, 0xFFFFFFFF, 0xA5A5A5A5, 0x5A5A5A5A, 1, 0xEDB0B007) for b in
                (0, 0xFFFFFFFF, 0xA5A5A5A5, 0x5A5A5A5A, 1, 0xEDB0B007)]
    patterns += [(rng.randrange(30_001), rng.getrandbits(32)) for _ in range(20_000)]
    patterns += [(v, v) for v in range(0, 30_001, 97)] + [(v, v ^ 0xFFFFFFFF) for v in range(0, 30_001, 97)]
    for words in patterns:
        if kept(core, words, SW, LONG):
            wrong.append(f"garbage counted: {words[0]:#x} {words[1]:#x}")
            break
    for us in (0, 7 * SECOND, 29 * SECOND):
        good = written(core, us)
        for bit in range(64):
            flipped = (good[0] ^ (1 << bit if bit < 32 else 0), good[1] ^ (1 << bit - 32 if bit >= 32 else 0))
            if kept(core, flipped, SW, LONG):
                wrong.append(f"a flipped bit {bit} counted")
                break
    for at in range(0, IDLE, 777_000):
        old, new = written(core, at), written(core, at + 10_000)
        if kept(core, (new[0], old[1]), SW, LONG) or kept(core, (old[0], new[1]), SW, LONG):
            wrong.append("a write cut in the middle counted")
            break
    if kept(core, None, SW, LONG):
        wrong.append("a board that keeps nothing counted something")
    return wrong


def out_of_range(core):
    """A pair that fits together and names more than there is to count (another firmware's longer rule)."""
    longer = hostbuild.core_with([("generated/bp_arm_spec.h", "#define BP_T_IDLE_TORQUE_OFF_US 300000000",
                                   "#define BP_T_IDLE_TORQUE_OFF_US 900000000")])
    return [] if kept(core, written(longer, 70 * SECOND), SW, LONG) == 0 else ["a time beyond the range counted"]


def never_longer_than_the_power(core):
    """The chip's memory outlives a power-on (ESP32 TRM 7.1: no reset level clears the RAM). A start that breaks off after
    it and ends in a software reset must not find the 29 s of the life before: no more counts than the board has had
    power."""
    wrong = []
    for power_us in (-(2 ** 62), -1, 0, 1_500_000, 20 * SECOND, 2 ** 62):     # a clock that is wrong altogether included
        got = kept(core, written(core, 29 * SECOND), SW, power_us)
        if got != max(0, min(power_us, 29 * SECOND)):
            wrong.append(f"{got / SECOND} s of silence on a board with power for {power_us / SECOND} s")
    r = held_arm(core=core)
    r.sb.reset(POWER_ON)
    r.sb.idle_keep[:] = written(core, 29 * SECOND)   # as if this start had never come to its first cycle
    r.sb.reset(SW)
    fell = fell_after(r, 32)
    if fell is None or fell < 29.5:
        wrong.append(f"a power-on whose first start broke off: let go after {fell} s")
    r.close()
    return wrong


PROMISES = (goes_on_across_restarts, never_lets_go_of_a_host, by_reset_reason, energise_counts, a_restart_writes_nothing,
            only_its_own_words_count, out_of_range, never_longer_than_the_power)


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

    def test_the_replay_of_a_trace_knows_the_kept_words(self):
        r = Rig(fs.v1_arm(present=HOME, torque=True))
        r.sb.advance(2 * SECOND)
        r.sb.reset(PANIC)
        r.sb.advance(SECOND)
        rc, out, err = r.replay()
        self.assertEqual(rc, 0, out + err)
        r.close()


W, K = "watchdog.c", "kernel.c"


class Fences(unittest.TestCase):
    """Each rule taken out of the core once: a promise breaks."""

    FAULTS = {
        "nothing is kept": ([(K, "    bp_idle_keep(k->hal->idle_keep, bp_watch_idle_us(&k->watch, k->board_us));\n", "")],
                            goes_on_across_restarts),
        "what was kept is not read": ([(W, "    w->last_hb_us = boot_us - idle_us;\n", "    (void)idle_us;\n    w->last_hb_us = boot_us;\n"),
                                       (W, "    w->energised_us = boot_us - idle_us;\n", "    w->energised_us = boot_us;\n")],
                                      goes_on_across_restarts),
        "the time since the restart is kept, not the whole": (
            [(K, "bp_watch_idle_us(&k->watch, k->board_us)", "k->board_us - k->board->probed_at_us")], goes_on_across_restarts),
        "a heartbeat does not count": ([(W, "    return now_us - reference(w);\n", "    (void)reference;\n    return now_us - w->energised_us;\n")],
                                       never_lets_go_of_a_host),
        "an ENERGISE does not count": ([(W, "    return now_us - reference(w);\n", "    (void)reference;\n    return now_us - w->last_hb_us;\n")],
                                       energise_counts),
        "any reset reason will do": ([(W, "    if (keep == NULL || !outlived(reset_reason)) return 0;\n", "    (void)outlived;\n    (void)reset_reason;\n    if (keep == NULL) return 0;\n")],
                                     by_reset_reason),
        "no check over the value": ([(W, "    if (check != idle_check(ms) || ms > IDLE_MS_MAX) return 0;\n", "    (void)check;\n    if (ms > IDLE_MS_MAX) return 0;\n")],
                                    only_its_own_words_count),
        "the check is the value itself": ([(W, "    return (ms ^ 0x1D1E7A3Bu) * 2654435761u ^ 0xB0A7D09Eu;\n", "    return ms;\n")],
                                          only_its_own_words_count),
        "no range": ([(W, "    if (check != idle_check(ms) || ms > IDLE_MS_MAX) return 0;\n", "    if (check != idle_check(ms)) return 0;\n")],
                     out_of_range),
        "written without a bound": ([(W, "    if (ms > IDLE_MS_MAX) ms = IDLE_MS_MAX;\n", "")], only_its_own_words_count),
        "the power's age is not asked": ([(W, "    return us > power_us ? power_us : us;\n", "    (void)power_us;\n    return us;\n")],
                                         never_longer_than_the_power),
        "a clock below zero is believed": ([(W, "    if (power_us < 0) return 0;\n", "")], never_longer_than_the_power),
        "the arm is let go at the restart": ([(K, "bp_idle_kept(k->hal->idle_keep, k->board->info.reset_reason, k->board->info.power_us)",
                                               "BP_T_IDLE_TORQUE_OFF_US")], by_reset_reason),
    }

    def test_every_rule_is_needed(self):
        hostbuild.need_compiler(self)
        for name, (edits, promise) in self.FAULTS.items():
            with self.subTest(fault=name):
                self.assertNotEqual(promise(hostbuild.core_with([SHORT, *edits])), [])


if __name__ == "__main__":
    unittest.main()
