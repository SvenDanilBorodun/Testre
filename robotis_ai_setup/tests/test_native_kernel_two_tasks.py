# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The link task and the bus task at the same time (spec B, B09): the core with its kernel on two real
threads under ThreadSanitizer (``native/firmware/host/two_tasks.c``).

``Sound`` runs it over several seeds, half of them with a link that has no room every third second.
``Fences`` proves that the run can fail: each planted fault is one exact edit of a copy of ``core/`` — every
memory order of ``core/xcore.h`` weakened in turn, the newest-value hand-over cut down to a double buffer,
and each rule of the hand-over (what is published before which answer, what a frame and an answer are
tagged with, whose room the up ring keeps) broken — and the run must end in a data race or a broken promise.
An edit whose text is no longer in the core fails the test, so no fence goes stale unseen.
"""

from __future__ import annotations

import concurrent.futures
import os
import re
import shutil
import subprocess
import sys
import unittest

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_HOST = os.path.join(_REPO, "native", "firmware", "host")
if _HOST not in sys.path:
    sys.path.insert(0, _HOST)

import hostbuild  # noqa: E402

TICKS = 20_000           # 200 s of board time, about 1 s of a core under ThreadSanitizer
TIMEOUT_S = 120          # a run takes 1–3 s on a fast computer, up to 49 s on two cores with four busy loops beside it
RUNS = [(seed, stall) for seed in range(1, 5) for stall in (0, 1)]
FAULT_RUNS = [(seed, stall) for seed in range(1, 13) for stall in (1, 0)]  # until one shows it: the rarest does in 1 of 2
COUNTS = re.compile(r"(\w+)=(\d+)")


def run(binary, seed, stall, ticks=TICKS):
    env = dict(os.environ, TSAN_OPTIONS="halt_on_error=1:abort_on_error=0:exitcode=66:report_thread_leaks=0")
    cmd = [binary, str(seed), str(ticks), str(stall)]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=TIMEOUT_S, env=env)
    if "unexpected memory mapping" in result.stderr and shutil.which("setarch"):
        # a Linux kernel whose address randomisation ThreadSanitizer's runtime does not know
        cmd = ["setarch", os.uname().machine, "-R", *cmd]
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=TIMEOUT_S, env=env)
    return result


class Sound(unittest.TestCase):
    def test_no_race_and_no_broken_promise(self):
        hostbuild.need_compiler(self)
        binary = hostbuild.build_two_tasks()
        with concurrent.futures.ThreadPoolExecutor(4) as pool:
            results = list(pool.map(lambda args: run(binary, *args), RUNS))
        for (seed, stall), result in zip(RUNS, results):
            with self.subTest(seed=seed, stall=stall):
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr[-4000:])
                seen = {name: int(value) for name, value in COUNTS.findall(result.stdout)}
                # the run was not idle: every kind of traffic crossed, and a stalled link lost some (floors: about half of the least seen on
                # those two busy cores)
                for name, least in (("acks", 450), ("frames", 200), ("episodes", 30), ("goals", 5000), ("items", 200),
                                    ("sessions", 5), ("flashes", 1), ("states", 10_000), ("updates", 5), ("chunks", 20)):
                    self.assertGreaterEqual(seen[name], least, f"{name}: {result.stdout}")
                if stall:
                    self.assertGreater(seen["drops"], 0, result.stdout)


# name: (file of core/, the text, what replaces it[, another text, …])
ORDERS = {
    "push without release": ("xcore.h", "&q->head, atomic_load_explicit(&q->head, memory_order_relaxed) + 1u, memory_order_release)",
                             "&q->head, atomic_load_explicit(&q->head, memory_order_relaxed) + 1u, memory_order_relaxed)"),
    "waiting without acquire": ("xcore.h", "return atomic_load_explicit(&q->head, memory_order_acquire) -",
                                "return atomic_load_explicit(&q->head, memory_order_relaxed) -"),
    "pop without release": ("xcore.h", "&q->tail, atomic_load_explicit(&q->tail, memory_order_relaxed) + 1u, memory_order_release)",
                            "&q->tail, atomic_load_explicit(&q->tail, memory_order_relaxed) + 1u, memory_order_relaxed)"),
    "room without acquire": ("xcore.h", "atomic_load_explicit(&q->tail, memory_order_acquire));",
                             "atomic_load_explicit(&q->tail, memory_order_relaxed));"),
    "publish without order": ("xcore.h", "l->back | BP_LATEST_NEW, memory_order_acq_rel)", "l->back | BP_LATEST_NEW, memory_order_relaxed)"),
    "take without order": ("xcore.h", "&l->middle, l->front, memory_order_acq_rel)", "&l->middle, l->front, memory_order_relaxed)"),
    "publish without acquire": ("xcore.h", "l->back | BP_LATEST_NEW, memory_order_acq_rel)", "l->back | BP_LATEST_NEW, memory_order_release)"),
    "take without release": ("xcore.h", "&l->middle, l->front, memory_order_acq_rel)", "&l->middle, l->front, memory_order_acquire)"),
}
RULES = {
    "a double buffer": ("xcore.h", """    l->back = atomic_exchange_explicit(&l->middle, l->back | BP_LATEST_NEW, memory_order_acq_rel) &
              (BP_LATEST_NEW - 1u);""", """    atomic_store_explicit(&l->middle, l->back | BP_LATEST_NEW, memory_order_release);
    l->back = l->back == 2u ? 1u : 2u;"""),
    "a slot handed back before it is read": ("kernel.c", """        const bp_kcmd_t *c = &k->commands[bp_spsc_first(&k->command_pos, BP_KCMD_QUEUE)];
        take_down(k);""", """        const bp_kcmd_t *c = &k->commands[bp_spsc_first(&k->command_pos, BP_KCMD_QUEUE)];
        bp_spsc_pop(&k->command_pos);
        take_down(k);"""),
    "the mode told a few cycles late": ("kernel.c",
                                        "    atomic_store_explicit(&k->accepts, k->episode << 8 | c->mode, memory_order_release);\n", "",
                                        "    k->cycle++;\n    take_down(k);", """    k->cycle++;
    if (k->cycle % 4u == 0u && mode_state(k->state))
        atomic_store(&k->accepts, k->episode << 8 | mode_of(k->state));
    take_down(k);"""),
    "the state told after the answer": ("kernel.c", """    publish_summary(k);
    k->last_cmd_id = cmd_id;
    bp_board_answer(k->board, k->session, cmd_id, result, detail);""", """    k->last_cmd_id = cmd_id;
    bp_board_answer(k->board, k->session, cmd_id, result, detail);
    for (volatile int i = 0; i < 2000; i++) {
    }"""),
    "a command taken without the newest facts": ("kernel.c", """        take_down(k);
        if (c->leave""", """        if (c->leave"""),
    "a frame without its episode": ("kernel.c", "if (d->frame_episode == k->episode && mode_state(k->state)) {",
                                    "if (d->frame_episode != 0u && mode_state(k->state)) {"),
    "flash beside a command under way": ("board.c", "    return waiting && state != BP_KERNEL_STATE_UPDATE ? BP_KERNEL_STATE_BOOT_PROBING : state;",
                                         "    (void)waiting;\n    return state;"),
    "a dropped command never counted back": ("kernel.c", "        } else {\n            bp_board_drop(k->board, c->session, cmd_id_of(&c->msg));\n",
                                             "        } else {\n"),
    # Not here, because nothing can see it: UPDATE published a cycle after the ACK of its DFU_BEGIN. BEGIN is accepted only in
    # states in which flash may be written anyway, so the link task's first DFU_DATA passes under the older word too.
    "the order to leave UPDATE dropped with its session": ("kernel.c", "        if (c->leave != BP_DFU_LEAVE_NO) {",
                                                           "        if (c->leave != BP_DFU_LEAVE_NO && c->session == k->session) {"),
    "the order to leave UPDATE never counted back": ("kernel.c", "            publish_summary(k);\n            bp_board_drop(k->board, c->session, 0);\n",
                                                     "            publish_summary(k);\n"),
    "an old session's answer sent": ("board.c", "if (session != 0u && o->session == session &&",
                                     "if (session != 0u &&"),
    "STATE takes the answers' room": ("board.c", "? BP_OUT_ANSWERS + BP_OUT_EVENTS\n", "? 0u\n"),
    "a loss that leaves no gap": ("board.c", "    b->tx_seq = (uint16_t)(b->tx_seq + (lost - b->lost_seen));\n", ""),
}


class Fences(unittest.TestCase):
    """Every planted fault ends a run (exit 66: a race; exit 1: a broken promise)."""

    def ends(self, fault):
        """(name, how the fault showed) — None when every run was clean."""
        name, (file, *edits) = fault
        core = hostbuild.core_with([(file, old, new) for old, new in zip(edits[::2], edits[1::2])])
        binary = hostbuild.build_two_tasks(core=core)
        for seed, stall in FAULT_RUNS:
            try:
                result = run(binary, seed, stall)
            except subprocess.TimeoutExpired:
                return name, "hung"  # seen once: a race report and a broken promise ending the program at once
            if result.returncode != 0:
                self.assertIn(result.returncode, (1, 66), result.stdout + result.stderr[-2000:])
                shown = result.stdout.strip() if result.returncode == 1 else "data race"
                self.assertTrue(shown.startswith("two_tasks: ") or "WARNING: ThreadSanitizer: data race" in result.stderr,
                                result.stdout + result.stderr[-2000:])
                return name, shown
        return name, None

    def judge(self, faults):
        hostbuild.need_compiler(self)
        with concurrent.futures.ThreadPoolExecutor(4) as pool:
            for name, shown in pool.map(self.ends, faults.items()):
                with self.subTest(fault=name):
                    self.assertIsNotNone(shown, "the run did not notice")

    def test_every_memory_order_is_needed(self):
        self.judge(ORDERS)

    def test_every_rule_of_the_hand_over_is_needed(self):
        self.judge(RULES)


if __name__ == "__main__":
    unittest.main()
