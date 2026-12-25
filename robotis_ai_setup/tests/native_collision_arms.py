# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The seven sound arms of the bench (``native_bench_arms.SHAPES``) led through poses in TELEOP on the soft board, nothing touching them: when does
the collision stop take one for a collision (spec B, B16)?"""

from __future__ import annotations

import contextlib
import functools
import importlib.util
import math
import os
import random
from unittest import mock

from native_bench_arms import v1
from test_native_collision import _scratch_tree
import b6_collision as b6
from edubotics_boardproto import arm_spec_gen as spec, convert
from edubotics_boardproto.reference import collision as model
from edubotics_devboard import softboard as S
from edubotics_devboard.rig import Rig
from lib import bench_arm, gravity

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


def checkout(case, *changes):
    """The checkout as the build session leaves it with ``changes`` to the arm spec: (its firmware's core, a context in which the bench's programs read
    its arm spec)."""
    root = os.path.join(_scratch_tree(case, *changes), "native")
    about = importlib.util.spec_from_file_location("b16_new_spec", os.path.join(root, "protocol", "edubotics_boardproto", "arm_spec_gen.py"))
    new = importlib.util.module_from_spec(about)
    about.loader.exec_module(new)
    numbers = model.Model(new.COLLISION_A, new.COLLISION_B, new.COLLISION_C, new.COLLISION_D, new.COLLISION_THETA,
                          [int(w / spec.RAD_PER_TICK) for w in new.COLLISION_OMEGA0_RAD_S])

    @contextlib.contextmanager
    def its_spec():
        with mock.patch.multiple(spec, **{name: getattr(new, name) for name in dir(new) if name.isupper()}), \
                mock.patch.object(b6.residuals, "__defaults__", (numbers,)):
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
