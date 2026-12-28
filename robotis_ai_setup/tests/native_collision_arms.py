# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The seven sound arms of the bench (``native_bench_arms.SHAPES``) led through poses in TELEOP on the soft board, nothing touching them: when does
the collision stop take one for a collision (spec B, B16)? And what lies under the claw then feels (``OnSomething``)."""

from __future__ import annotations

import contextlib
import functools
import importlib.util
import math
import os
import random
import types
from unittest import mock

from native_bench_arms import ShapedBus, TICK, fs, ticks_per_nm, v1
from test_native_collision import _scratch_tree
import b6_collision as b6
from edubotics_boardproto import arm_spec_gen as spec, convert
from edubotics_boardproto.reference import collision as model
from edubotics_devboard import softboard as S
from edubotics_devboard.rig import Rig
from lib import announce, bench_arm, driver_ast, gravity, trips

SEED = 16
POSES = 4000
ABOVE_THE_TABLE_M = 0.03
SPEED_RAD_S = 1.0
RESTS_S = 0.4                    # longer than the 150 ms of the debounce, once the joint has come to rest
DETECTOR_ARMED = 1 << 2          # STATE flags
FITTED = ("BP_TEST_FITTED=1",)
RIGHT_WEIGHTS = ('GRAVITY_LINK_MASSES = _geometry["V1_LINK_MASSES"]', f"GRAVITY_LINK_MASSES = {gravity.CAD_MASSES!r}")


@functools.lru_cache(maxsize=1)
def poses(count=POSES):
    """Seeded poses of the whole reach above the table, joints 1 to 5 in rad, each near the one before (the way from one to the next is short)."""
    geometry, rnd, left = bench_arm.driver_ast.load_geometry(), random.Random(SEED), []
    while len(left) < count:
        q = tuple(rnd.uniform(lo, hi) for lo, hi in spec.JOINT_LIMITS_RAD[:5])
        if geometry.lowest_z(list(q), geometry.V1) > ABOVE_THE_TABLE_M:
            left.append(q)
    out, at = [], tuple(bench_arm.HOME_ARM_RAD)
    while left:
        at = min(left, key=lambda q: way(at, q))
        left.remove(at)
        out.append(at)
    return out


def hangs(sag):
    """The arm spec's line for an arm that hangs ``sag`` times the tower guard's design: what B6's maps would find."""
    line = f"HANG_TICKS_PER_LOAD = {spec.HANG_TICKS_PER_LOAD!r}"
    # measured, so never the design's very number: with that the renderer takes no fit
    return line, "HANG_TICKS_PER_LOAD = (0.0, " + ", ".join(f"{-1.001 * ticks_per_nm(j, sag) / a:.5f}" for j, a in zip((2, 3, 4), spec.COLLISION_A[1:4])) + ", 0.0)"


class OnSomething(ShapedBus):
    """The shaped arm with something under its claw: a spring of ``stiff`` N/m whose top is ``top`` m above the table (None: nothing there), damped. Its
    force comes back into joints 2 to 4 and into their loads. The joints give way as the tower guard says and carry ``masses``; the motors know no limit.
    (The joints of this simulation are light, 17 to 42 g at the claw: a stiffer thing rings at steps of a millisecond. What stands still is right: the
    claw gives way by 0.11 N/mm at HOME, far less than anything it meets.)"""
    masses, stiff, top, force, z = gravity.CAD_MASSES, 2000.0, None, 0.0, None
    DAMPING_N_S_M = 8.0
    carries_nm = (0.0, 0.0, 0.0)
    peak = 0.0

    @classmethod
    def arm(cls, shape, **about):
        bus = v1(shape, present=[convert.rad_to_tick(q, 1) for q in (*bench_arm.HOME_ARM_RAD, spec.GRIPPER_OPEN_RAD)])
        bus.__class__ = cls
        for name, value in about.items():
            setattr(bus, name, value)
        return bus

    def _pull(self):
        self.lies_at_m = None
        q = [(self.servo(sid).reading() - spec.CENTER_TICK) * TICK for sid in range(1, 6)]
        z, geometry = announce.fingertip(q)[2], driver_ast.load_geometry()
        placed = types.SimpleNamespace(V1=geometry.V1, link_frames=lambda _pose, frames=geometry.link_frames(q): frames)
        self.at, self.lever = (q, z), []
        for joint in (1, 2, 3):
            turned = list(q)
            turned[joint] += 1e-4
            self.lever.append((announce.fingertip(turned)[2] - z) / 1e-4)
        self.weight_nm = gravity.holding_torques(placed, q, self.payload_g, self.masses)
        self._push()

    def _push(self):
        q, z = self.at
        z += sum(lever * ((self.servo(sid).reading() - spec.CENTER_TICK) * TICK - q[sid - 1]) for lever, sid in zip(self.lever, (2, 3, 4)))
        down, self.z = 0.0 if self.z is None else (self.z - z) * 1000.0, z
        self.force = 0.0 if self.top is None or z >= self.top else max(0.0, self.stiff * (self.top - z) + self.DAMPING_N_S_M * down)
        self.peak = max(self.peak, self.force)
        self.carries_nm = tuple(nm + self.force * lever for nm, lever in zip(self.weight_nm, self.lever))
        for sid, nm in zip((2, 3, 4), self.carries_nm):
            servo = self.servo(sid)
            servo.pull = nm * ticks_per_nm(sid, servo.shape["sag"]) * servo.shape["wn"] ** 2

    def _gravity_torque(self, s):
        if not 2 <= s.id <= 4:
            return 0.0
        nm = self.carries_nm[s.id - 2]
        return nm - (s.push + s.pull) / s.shape["wn"] ** 2 / ticks_per_nm(s.id, s.shape["sag"]) if s.output() and s.w == 0.0 else nm

    def _integrate(self, t_us):
        while self._t_phys + fs.SIM_TICK_US <= t_us:
            self._t_phys += fs.SIM_TICK_US
            self.ticks += 1
            if self.ticks % 10 == 0 or self.z is None:
                self._pull()
                self._refresh_protection(self._t_phys)
            else:
                self._push()
            for s in self.servos:
                s.now_ms = self._t_phys
                if s.pending_torque_at is not None and s.pending_torque_at <= self._t_phys:
                    s.reg[fs.REG_TORQUE_ENABLE] = 1
                    s._torque_changed()
                s.step()


def checkout(case, *changes):
    """The checkout as the build session leaves it with ``changes`` to the arm spec: (its firmware's core, a context in which the bench's programs read
    its arm spec)."""
    root = os.path.join(_scratch_tree(case, *changes), "native")
    about = importlib.util.spec_from_file_location("b16_new_spec", os.path.join(root, "protocol", "edubotics_boardproto", "arm_spec_gen.py"))
    new = importlib.util.module_from_spec(about)
    about.loader.exec_module(new)
    numbers = model.Model(new.COLLISION_A, new.COLLISION_B, new.COLLISION_C, new.COLLISION_D, new.COLLISION_THETA,
                          [int(w / spec.RAD_PER_TICK) for w in new.COLLISION_OMEGA0_RAD_S], new.HANG_TICKS_PER_LOAD)

    @contextlib.contextmanager
    def its_spec():
        with mock.patch.multiple(spec, **{name: getattr(new, name) for name in dir(new) if name.isupper()}), \
                mock.patch.object(b6.residuals, "__defaults__", (numbers,)), mock.patch.object(b6.looked_away_ms, "__defaults__", (numbers,)), \
                mock.patch.object(b6.one_lift, "__defaults__", (numbers,)), mock.patch.object(b6.climbs_cm, "__defaults__", (numbers,)), mock.patch.object(b6, "STOP_NUMBERS", trips.numbers_of(new)):
            yield
    return os.path.join(root, "firmware", "core"), its_spec


def way(a, b):
    return max(abs(x - y) for x, y in zip(a, b))


def led_through(shape, these, *, tracker=True, **board):
    """{"armed": a cycle in which the stop judged, "trips": [(the pose, the joints)]}: ``shape`` follows a stream in TELEOP from pose to pose and rests in
    each. After a trip it is taken up again where it stands. ``board``: the soft board's own arguments (``defines``, ``core``)."""
    begin = these[0]
    r = Rig(v1(shape, present=[convert.rad_to_tick(q, 1) for q in (*begin, spec.GRIPPER_OPEN_RAD)]), trace=False, variant=S.BENCH, tracker=tracker, **board)
    try:
        r.cycles(2)
        r.session()
        assert r.do("ENERGISE") == "ok" and r.do("MODE", mode=1, reserved=0) == "ok"
        at, armed, trips, seen = begin, False, [], 0
        for q in these:
            steps = max(1, math.ceil(way(at, q) / SPEED_RAD_S * 100))
            for i in range(1, steps + round(RESTS_S * 100) + 1):
                f = min(1.0, i / steps)
                r.setpoint(convert.command_ticks([a + (b - a) * f for a, b in zip(at, q)] + [spec.GRIPPER_OPEN_RAD]))
                r.run_us(10_000)
            at = q
            armed = armed or bool(r.last_state()["flags"] & DETECTOR_ARMED)
            found = r.events("collision")
            if len(found) > seen:
                seen = len(found)
                trips.append(([round(x, 3) for x in q], found[-1]["joint_mask"]))
                assert r.do("CLEAR_LATCH", mask=r.latch) == "ok" and r.do("MODE", mode=1, reserved=0) == "ok"
            assert r.state == "teleop", (shape, q, r.state, r.latch)
        return {"armed": armed, "trips": trips}
    finally:
        r.close()
