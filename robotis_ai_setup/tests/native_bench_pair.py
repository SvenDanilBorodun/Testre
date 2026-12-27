# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The simulated leader and follower for the bench programs that wait for the leader arm (spec B, B17).

The real arm link's core, the real client and the soft board on one injected time line (``edubotics_devboard.teleop_rig``); a hand
moves the leader (``hand``: seconds → six radians). ``PairCase.on_pair`` runs a whole program there and reads its record.
"""

from __future__ import annotations

import argparse
import json
import math
import os

from native_bench_hat import BenchCase, hostbuild, patient
from native_bench_said import unlisted
from edubotics_armlink.discovery import FollowerLink
from edubotics_devboard import teleop_rig as T
from lib import pair, records

REST = list(T.POSE)


def resting(_t):
    return REST


def busy(t):
    """A student's hand: every joint through half a radian at least, up to about 2 rad/s, never quite still."""
    turn = 2 * math.pi * t
    swing = (0.45 * math.sin(0.23 * turn) + 0.1 * math.sin(0.9 * turn), 0.28 * math.sin(0.31 * turn) + 0.06 * math.sin(1.1 * turn),
             0.28 * math.sin(0.27 * turn + 1.0) + 0.06 * math.sin(0.8 * turn), 0.4 * math.sin(0.19 * turn + 0.5) + 0.1 * math.sin(1.3 * turn),
             0.45 * math.sin(0.37 * turn), 0.3 * math.sin(0.41 * turn + 2.0))
    ease = min(1.0, t / 3.0)
    return [q + ease * s for q, s in zip(REST, swing)]


def visiting(t):
    """A hand that moves the arm for a second and a half and lets it rest for one."""
    whole, part = divmod(t, 2.5)
    return busy(3.0 + 1.5 * whole + min(part, 1.5))


class SimPair:
    """A ``TeleopRig`` whose leader follows ``hand`` and whose engine is the program's ``Pair``."""

    def __init__(self, hand=resting, flicker=None, **rig_kw):
        self.hand, self.flicker = hand, flicker
        self.rig = T.TeleopRig(energise=False, leader_pose=REST, rediscover=self._found, **rig_kw)
        self.began = self.out_us = None
        self.in_again_at, self.in_again = math.inf, False
        step = self.rig.step

        def moved_step():
            if self.began is not None or self.flicker is not None:
                ticks = T.ticks_of(REST if self.began is None else self.hand(self.rig.now_s() - self.began))
                if self.flicker is not None:
                    ticks = [t + self.flicker.choice((-1, 0, 0, 0, 1)) for t in ticks]
                self.rig.set_leader_ticks(ticks)
            step()
        self.rig.step = moved_step
        self.rig.engine._pump = moved_step

    def begin(self):
        self.began = self.rig.now_s()

    def push(self, at_s, permille=400.0, for_s=0.6):
        """Something pushes the arm at joint 2, so many seconds after the hand began to move, each time it begins."""
        step, bus = self.rig.step, self.rig.bus

        def pushed():
            since = 0.0 if self.began is None else self.rig.now_s() - self.began
            bus.set_external_load(2, permille if at_s < since < at_s + for_s else 0.0)
            step()
        self.rig.step = self.rig.engine._pump = pushed

    def unplug(self, seconds=math.inf):
        """The board's cable is out (``out_us``: the board's clock then), and in again after ``seconds``; the arm link looks for it by itself."""
        self.rig.port.failed, self.out_us, self.in_again_at = True, self.rig.sb.now_us, self.now() + seconds

    def _found(self, rig):
        if rig.now_s() < self.in_again_at:
            return None
        self.in_again = True
        client, result = rig.new_port_client()
        return FollowerLink("the same cable", client, result.hello_ack)

    def make(self, **callbacks):
        for name, callback in callbacks.items():
            setattr(self.rig.engine, name, callback)
        self.rig.engine.connect = lambda: T.C.Result(True, "ok")      # the rig has said HELLO already
        return self.rig.engine

    def now(self):
        return self.rig.now_s()

    def sleep(self, seconds):
        self.rig.run_for(seconds)

    def wait(self, seconds, until=None):
        """``Pair.wait`` on this time line."""
        end = self.now() + seconds
        while self.now() < end:
            if until is not None and until():
                return True
            self.rig.run_for(max(self.rig.quantum_s, min(0.05, end - self.now())))
        return until is not None and until()


class PairCase(BenchCase):
    def runTest(self):
        """So that a script can make one."""

    def on_pair(self, program, *, hand=resting, answer=None, sim=None, args=None, starts_moving=None, **options):
        """``program.run`` on the simulated pair: (verdict or the sentence, the record's document or None, what it said)."""
        hostbuild.need_compiler(self)
        sim = sim or SimPair(hand)
        self.addCleanup(sim.rig.close)
        said = []
        base = dict(port="sim", leader_port="sim", bench=True, arm_serial="V1-TEST", supply="t", pc_model="t", os_build="t", cpu="t", ram_gb=8,
                    power="mains", notes="", records_dir=self.tmp(), image_sha256="", trial=None)
        args = args or argparse.Namespace(**dict(base, **options))

        answers = patient(answer or (lambda _prompt: ""))

        def ask(prompt):
            said.append("? " + prompt)
            sim.began = None                  # he reads, and his hand rests
            if starts_moving is not None and starts_moving in prompt:
                sim.begin()
            return answers(prompt)

        def say(text):
            said.append(text)
            if text.startswith(pair.GO):
                sim.begin()

        with pair.Pair(sim.make, wait=sim.wait, clock=sim, say=say) as link:
            try:
                link.connect()
                verdict = program.run(link, args, "2026-12-23T00:00:00Z", ask=ask)
            except (pair.BenchStop, KeyboardInterrupt) as exc:
                verdict = f"{type(exc).__name__}: {exc}"
        self.assertEqual(records.damaged(args.records_dir), [])
        self.assertEqual(unlisted("\n".join([*said, verdict])), [], "said of the arm, and in no program's list of sentences")
        mine = [doc for doc in records.load(args.records_dir) if doc["gate"] == program.GATE]        # the oldest first, by when each began
        return verdict, mine[-1] if mine else None, said


__all__ = ["PairCase", "SimPair", "resting", "busy", "visiting", "REST", "pair"]
