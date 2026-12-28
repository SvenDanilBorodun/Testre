# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The collision stop on the follower board (spec B, B16; appendix protocol §7.4; owner O10, N7, M5 = (a)).

The arm spec: the gravity model's chain and masses ARE the driver geometry's (read from its source, the fixed
rotations bit-equal to its ``_V1_FIXED``), the detector's gate, debounce, settle window and relax re-captures
equal today's OMX e-stop, the compiled scope is ``('teleop',)`` until X11, and the renderer refuses what the C
core cannot do. The gravity model: the Python reference equals the driver's ``limp_gravity_torques`` bit for bit,
the firmware's float32 port (``core/gravity.c``) within 1·10⁻⁴ N·m over 5 000 seeded poses of the whole joint
range plus HOME and the observation pose. The detector (``core/collision.c``) gives the reference's decisions
exactly and its residuals within the runner's tolerance (``vectors/collision``, also with ``-funsigned-char``);
each listed mutant fails at least one vector. A missed reply (``Dropout``; owner decision 2026-12-14): a position
three cycles old moves the prediction by at most 2.1 load units at the gate speed (38.8 accelerating at the
simulated motor's limit), one of a faster joint is not used, a pause is bounded, and the trip times under
per-servo loss are pinned. The kernel's stop on the soft board (``Detector``, ``Relax``, ``Teleop``, ``Names``): a
contact trips at cycle 15 ± 1 in TELEOP and, only when CONFIG adds them, in SETPOINT and PROGRAM, also while replies
go missing (each trial equal to the reference's) and after a mode's or a path's end until the arm rests
(``PathEnd``, owner decision 2026-12-14); the trip freezes the source, holds in place, once more at +0.35 s,
latches ``COLLISION`` and raises ``collision`` with the joints and residuals; the settle window follows
ENERGISE, a mode entry and CLEAR_LATCH. A trip is one of the board's counted stops (``ACollisionIsAStop``): no order from before
it is done.
"""

from __future__ import annotations

import ast
import functools
import importlib.util
import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
for _p in (os.path.join(_REPO, "native", "devboard"), os.path.join(_REPO, "native", "protocol"),
           os.path.join(_REPO, "native", "protocol", "vectors"), os.path.join(_REPO, "native", "firmware", "host"),
           os.path.join(_REPO, "native", "armlink")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import arm_spec  # noqa: E402
import gen_collision_vectors as gcv  # noqa: E402
import hostbuild  # noqa: E402
import reference_paths  # noqa: E402
import render  # noqa: E402
from edubotics_boardproto import arm_spec_gen as spec  # noqa: E402
from edubotics_boardproto.reference import collision as ref  # noqa: E402
from edubotics_boardproto.reference.rng import Fnv1a, SplitMix64  # noqa: E402
from edubotics_devboard import feetech_sim as fs  # noqa: E402

CORE = os.path.join(_REPO, "native", "firmware", "core")
FWBUILD = os.path.join(_REPO, "native", "firmware", "hat_a", "tools", "fwbuild.py")
VECTORS = os.path.join(_REPO, "native", "protocol", "vectors", "collision")
TAU_TOL_NNM = 100_000            # 1·10⁻⁴ N·m: the spec's tolerance (appendix protocol §7.4)
HOME_Q = (0.0, 0.64, 0.64, 0.0, 0.0)
OBSERVATION_Q = (0.0, 0.10, 2.20, -1.61, 0.0)
SEED_5000 = 0xB16_5000


def driver_geometry():
    """Today's driver geometry (pure Python, ``math`` only), loaded from its file."""
    path = reference_paths.abspath(reference_paths.DRIVER_GEOMETRY)
    found = importlib.util.spec_from_file_location("_collision_test_geometry", path)
    module = importlib.util.module_from_spec(found)
    found.loader.exec_module(module)
    return module


def product_literals(name, names):
    """Module-level literals of a product file named in ``reference_paths.PRODUCT_PATHS`` (by AST, never run)."""
    with open(reference_paths.abspath(reference_paths.PRODUCT_PATHS[name]), encoding="utf-8") as fh:
        tree = ast.parse(fh.read())
    out = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            if node.targets[0].id in names:
                out[node.targets[0].id] = ast.literal_eval(node.value)
    return out


def f32(x):
    return struct.unpack("<f", struct.pack("<f", float(x)))[0]


FILES = {"collision": "detector.json", "gravity": "gravity.json", "hold": "hold.json"}


def run_family(family, path, flags=(), defines=()):
    """The kernel vector runner on one collision family: its parsed summary line and its output."""
    binary = hostbuild.build_kernel_vectors(extra_flags=flags, defines=defines)
    out = hostbuild.run(binary, family, path)
    m = re.search(r"^family=(\S+) cases=(\d+) mismatches=(\d+) hash=([0-9a-f]{8})$", out.stdout, re.M)
    worst = re.search(r"^%s max_err=(\d+)$" % family, out.stdout, re.M)
    return {"rc": out.returncode, "cases": int(m.group(2)) if m else None,
            "mismatches": int(m.group(3)) if m else None, "hash": m.group(4) if m else None,
            "worst": int(worst.group(1)) if worst else None, "stdout": out.stdout, "stderr": out.stderr}


# ── the arm spec ────────────────────────────────────────────────────────────
class ArmSpec(unittest.TestCase):
    def test_the_chain_is_the_driver_geometrys(self):
        g = driver_geometry()
        self.assertEqual(arm_spec.GRAVITY_JOINT_XYZ, tuple(xyz for xyz, _rot in g._V1_FIXED))
        self.assertEqual(arm_spec.GRAVITY_FIXED_ROT, tuple(rot for _xyz, rot in g._V1_FIXED), "bit for bit")
        self.assertEqual(arm_spec.GRAVITY_JOINT_RPY, (g._V1_J1_RPY, g._V1_J2_RPY, g._V1_J3_RPY, g._V1_J4_RPY,
                                                      g._V1_J5_RPY))
        self.assertEqual(arm_spec.GRAVITY_JOINT_AXES, g._V1_AXES)
        self.assertEqual(arm_spec.GRAVITY_TORQUE_AXIS, g._TOWER_DROOP_AXIS_LOCAL)
        self.assertEqual(arm_spec.GRAVITY_LINK_MASSES, g.V1_LINK_MASSES)
        self.assertEqual(arm_spec.GRAVITY_M_S2, g.TOWER_GRAVITY_M_S2)
        self.assertEqual(spec.GRAVITY_LINK_MASSES, g.V1_LINK_MASSES, "the app copy carries them")

    def test_the_chain_is_read_from_the_driver_never_copied(self):
        # A scratch tree whose driver geometry states another link mass: arm_spec.py follows it (and the hash moves).
        root = tempfile.mkdtemp(prefix="b16-chain-")
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        for rel in ("native/protocol/arm_spec.py", "native/protocol/reference_paths.py",
                    reference_paths.DRIVER_GEOMETRY):
            dest = os.path.join(root, *rel.split("/"))
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            shutil.copy2(os.path.join(_REPO, *rel.split("/")), dest)
        geometry = os.path.join(root, *reference_paths.DRIVER_GEOMETRY.split("/"))
        with open(geometry, encoding="utf-8") as fh:
            text = fh.read()
        self.assertEqual(text.count("(2, 0.388301176905213,"), 1)
        with open(geometry, "w", encoding="utf-8") as fh:
            fh.write(text.replace("(2, 0.388301176905213,", "(2, 0.5,"))
        found = importlib.util.spec_from_file_location("_scratch_arm_spec",
                                                       os.path.join(root, "native", "protocol", "arm_spec.py"))
        scratch = importlib.util.module_from_spec(found)
        found.loader.exec_module(scratch)
        self.assertEqual(scratch.GRAVITY_LINK_MASSES[1][1], 0.5)
        self.assertNotEqual(render.arm_spec_hash(scratch), render.arm_spec_hash(arm_spec))

    def test_a_missing_driver_name_stops_the_arm_spec(self):
        with self.assertRaises(LookupError):
            arm_spec._reference_literals("DRIVER_GEOMETRY", ("_V1_J6_XYZ",))

    def test_the_omx_e_stop_values(self):
        detector = product_literals("COLLISION_DETECTOR", ("DEFAULT_VELOCITY_GATE", "DEFAULT_DEBOUNCE_MS",
                                                           "OVERLOAD_BIT"))
        monitor = product_literals("COLLISION_MONITOR", ("COLLISION_SETTLE_WINDOW_S", "RELAX_RESEND_EVERY_S"))
        self.assertEqual(arm_spec.COLLISION_VELOCITY_GATE_RAD_S, detector["DEFAULT_VELOCITY_GATE"])
        self.assertEqual(arm_spec.COLLISION_DEBOUNCE_CYCLES * 1000 // arm_spec.LOOP_HZ, detector["DEFAULT_DEBOUNCE_MS"])
        self.assertEqual(arm_spec.COLLISION_DEBOUNCE_CYCLES * 1000 % arm_spec.LOOP_HZ, 0)
        self.assertEqual(dict((n, m) for m, n in arm_spec.STATUS_BITS)["overload"], detector["OVERLOAD_BIT"])
        self.assertEqual(arm_spec.COLLISION_SETTLE_WINDOW_S, monitor["COLLISION_SETTLE_WINDOW_S"])
        self.assertEqual(arm_spec.COLLISION_RELAX_RESEND_EVERY_S, monitor["RELAX_RESEND_EVERY_S"])
        self.assertEqual(arm_spec.COLLISION_RELAX_SENDS, 2, "not the monitor's three: its message can be lost, the board's cannot")

    def test_the_compiled_scope_is_teleop_until_x11(self):
        # Owner N7 (O10, M5 = (a)): ('teleop', 'program') in the first build after X11's 180 legs show 0 false trips
        # and the owner signed the stop; that build changes this line on purpose. SETPOINT stays off.
        self.assertEqual(arm_spec.COLLISION_SCOPE_COMPILED, ("teleop",))
        self.assertNotIn("setpoint", arm_spec.COLLISION_SCOPE_COMPILED)
        self.assertEqual(ref.compiled_scope_bits(), 0)

    def test_the_design_values_hold_until_b6(self):
        # No bench record yet: a = the simulator's load per N·m per servo model, b = c = d = 0, θ = 300, ω0 = the
        # gate. A B6 fit replaces them together with COLLISION_FIT_RECORD.
        if arm_spec.COLLISION_FIT_RECORD is not None:
            self.skipTest(f"fitted from {arm_spec.COLLISION_FIT_RECORD}")
        self.assertEqual(arm_spec.COLLISION_A, tuple(fs.LOAD_GAIN_PER_NM[m] for m in fs.V1_MODELS[:5]))
        self.assertEqual(arm_spec.COLLISION_B + arm_spec.COLLISION_C + arm_spec.COLLISION_D, (0.0,) * 15)
        self.assertEqual(arm_spec.COLLISION_THETA, (300.0,) * 5)
        self.assertEqual(arm_spec.COLLISION_OMEGA0_RAD_S, (arm_spec.COLLISION_VELOCITY_GATE_RAD_S,) * 5)
        guard = driver_geometry()
        for k, a, rad, nm in zip(arm_spec.HANG_TICKS_PER_LOAD[1:4], arm_spec.COLLISION_A[1:4], guard.TOWER_DROOP_DESIGN_ENV_V1_RAD, guard.TOWER_DROOP_TAU_AC_V1_NM):
            self.assertAlmostEqual(k, -rad / nm / arm_spec.RAD_PER_TICK / a, delta=0.0006, msg="the tower guard's design, a load unit")
        self.assertIn("#define BP_COLLISION_FITTED 0 ", render.render_arm_spec_all(render.load_arm_spec())["native/firmware/core/generated/bp_arm_spec.h"])

    def test_the_renderer_refuses_what_the_core_cannot_do(self):
        def spec_with(**changes):
            module = render.load_arm_spec()
            for name, value in changes.items():
                setattr(module, name, value)
            return module

        for changes in ({"COLLISION_SCOPE_COMPILED": ("program",)}, {"COLLISION_SCOPE_COMPILED": ("teleop", "jog")},
                        {"COLLISION_SCOPE_COMPILED": ("teleop", "teleop")}, {"COLLISION_THETA": (300.0,) * 4},
                        {"COLLISION_THETA": (300.0, 300.0, 0.0, 300.0, 300.0)},
                        {"COLLISION_A": (340.0, 204.0, math.inf, 340.0, 340.0)},
                        {"COLLISION_B": (0, 0, 0, 0, 0)}, {"COLLISION_OMEGA0_RAD_S": (-0.01,) * 5},
                        {"COLLISION_DEBOUNCE_CYCLES": 0}, {"COLLISION_DEBOUNCE_CYCLES": 256},
                        {"COLLISION_STALE_CYCLES": -1}, {"COLLISION_STALE_CYCLES": 255},
                        {"COLLISION_TAIL_REST_S": 0.15}, {"COLLISION_TAIL_MAX_S": 0.29},
                        {"COLLISION_TAIL_MAX_S": 1.2500005},
                        {"HANG_TICKS_PER_LOAD": (0.0, 0.068, -0.082, -0.164, 0.0)}, {"HANG_TICKS_PER_LOAD": (-0.1, -0.068, -0.082, -0.164, 0.0)},
                        {"HANG_TICKS_PER_LOAD": (0.0, -0.068, -0.30, -0.164, 0.0)}, {"HANG_TICKS_PER_LOAD": (0.0, -0.068, 0.0, -0.164, 0.0)},
                        {"COLLISION_PAYLOAD_G": -1}, {"COLLISION_PAYLOAD_G": 200.0}, {"COLLISION_PAYLOAD_G": 1001},
                        # any text armed the stop, with every design value unchanged
                        *({**MEASURED, "COLLISION_FIT_RECORD": record} for record in ("", "design", "B6", "B6-1", "B6-20270115-1, B6-20270115-2", "B6-20270115-1,", "C0-20270115-1")),
                        {"COLLISION_FIT_RECORD": "B6-20270115-1"}, {**MEASURED, "COLLISION_FIT_RECORD": "B6-20270115-1", "COLLISION_A": arm_spec.COLLISION_A},
                        {**MEASURED, "COLLISION_FIT_RECORD": "B6-20270115-1", "HANG_TICKS_PER_LOAD": arm_spec.HANG_TICKS_PER_LOAD},
                        {"COLLISION_RELAX_SENDS": 0}, {"COLLISION_SETTLE_WINDOW_S": 0.5000005},
                        {"COLLISION_VELOCITY_GATE_RAD_S": 33 * arm_spec.RAD_PER_TICK},
                        {"COLLISION_FIT_RECORD": 7}, {"COLLISION_SCOPE_COMPILED": ("teleop", "program")}, {"GRAVITY_LINK_MASSES": arm_spec.GRAVITY_LINK_MASSES[:4]}):
            with self.subTest(changes=list(changes)):
                with self.assertRaises(ValueError):
                    render.render_arm_spec_all(spec_with(**changes))
        for record in ("B6-20270115-1", "B6-20270115-1,B6-20270115-12,X11-20270201-3"):
            render.render_arm_spec_all(spec_with(**MEASURED, COLLISION_SCOPE_COMPILED=("teleop", "program"), COLLISION_FIT_RECORD=record))
        # what a soft arm hangs, 2.4 times the design, is no reason to refuse it; what matters is ticks a N·m, not ticks a load unit
        render.render_arm_spec_all(spec_with(HANG_TICKS_PER_LOAD=(0.0, -0.17, -0.2, -0.41, 0.0)))
        render.render_arm_spec_all(spec_with(COLLISION_A=(340.0, 102.0, 102.0, 170.0, 340.0), HANG_TICKS_PER_LOAD=(0.0, -0.34, -0.4, -0.82, 0.0)))

    def test_the_compiled_header_values(self):
        hostbuild.need_compiler(self)
        program = r"""
#include <stdio.h>
#include "collision.h"
#include "generated/bp_arm_spec.h"
static const float xyz[5][3] = BP_GRAVITY_JOINT_XYZ_INIT;
static const float rot[5][3][3] = BP_GRAVITY_FIXED_ROT_INIT;
static const float axes[5][3] = BP_GRAVITY_JOINT_AXES_INIT;
static const float torque_axis[3] = BP_GRAVITY_TORQUE_AXIS_INIT;
static const int frame[5] = BP_GRAVITY_MASS_FRAME_INIT;
static const float kg[5] = BP_GRAVITY_MASS_KG_INIT;
static const float com[5][3] = BP_GRAVITY_MASS_COM_INIT;
int main(void)
{
    int i, j, k;
    const bp_collision_model_t *m = &bp_collision_compiled;
    printf("ints %d %u %d %d %d %d %d %d %d %d\n", BP_COLLISION_JOINTS, (unsigned)BP_COLLISION_SCOPE_COMPILED_ADD,
           BP_COLLISION_GATE_STEPS, BP_COLLISION_DEBOUNCE_CYCLES, BP_COLLISION_SETTLE_US, BP_COLLISION_RELAX_EVERY_US,
           BP_COLLISION_RELAX_SENDS, BP_COLLISION_STALE_CYCLES, BP_COLLISION_TAIL_REST_US, BP_COLLISION_TAIL_MAX_US);
    for (j = 0; j < 5; j++)
        printf("model %.9g %.9g %.9g %.9g %.9g %d %.9g\n", m->a[j], m->b[j], m->c[j], m->d[j], m->theta[j],
               (int)m->omega0_steps[j], m->hang[j]);
    printf("g %.9g %.9g\n", BP_GRAVITY_M_S2, BP_RAD_PER_TICK_F);
    for (i = 0; i < 5; i++) {
        printf("xyz %.9g %.9g %.9g\n", xyz[i][0], xyz[i][1], xyz[i][2]);
        printf("axis %.9g %.9g %.9g\n", axes[i][0], axes[i][1], axes[i][2]);
        printf("mass %d %.9g %.9g %.9g %.9g\n", frame[i], kg[i], com[i][0], com[i][1], com[i][2]);
        for (j = 0; j < 3; j++)
            for (k = 0; k < 3; k++) printf("rot %d %d %d %.9g\n", i, j, k, rot[i][j][k]);
    }
    printf("torque_axis %.9g %.9g %.9g\n", torque_axis[0], torque_axis[1], torque_axis[2]);
    return 0;
}
"""
        with tempfile.TemporaryDirectory() as tmp:
            src, binary = os.path.join(tmp, "p.c"), os.path.join(tmp, "p")
            with open(src, "w", encoding="utf-8") as fh:
                fh.write(program)
            build = subprocess.run([hostbuild.compiler(), *hostbuild.CFLAGS, "-I", CORE, src,
                                    os.path.join(CORE, "collision.c"), os.path.join(CORE, "gravity.c"), "-o", binary,
                                    *hostbuild.LDLIBS], capture_output=True, text=True)
            self.assertEqual(build.returncode, 0, build.stderr)
            out = hostbuild.run(binary)
        self.assertEqual(out.returncode, 0, out.stderr)
        rows = [line.split() for line in out.stdout.splitlines()]
        a = arm_spec
        ints = next(r for r in rows if r[0] == "ints")[1:]
        self.assertEqual([int(v) for v in ints], [
            5, 0, math.floor(a.COLLISION_VELOCITY_GATE_RAD_S / a.RAD_PER_TICK), a.COLLISION_DEBOUNCE_CYCLES,
            round(a.COLLISION_SETTLE_WINDOW_S * 1e6), round(a.COLLISION_RELAX_RESEND_EVERY_S * 1e6),
            a.COLLISION_RELAX_SENDS, a.COLLISION_STALE_CYCLES, round(a.COLLISION_TAIL_REST_S * 1e6),
            round(a.COLLISION_TAIL_MAX_S * 1e6)])
        models = [r[1:] for r in rows if r[0] == "model"]
        for j in range(5):
            self.assertEqual([f32(v) for v in models[j][:5]],
                             [f32(x) for x in (a.COLLISION_A[j], a.COLLISION_B[j], a.COLLISION_C[j], a.COLLISION_D[j],
                                               a.COLLISION_THETA[j])])
            self.assertEqual(int(models[j][5]), math.floor(a.COLLISION_OMEGA0_RAD_S[j] / a.RAD_PER_TICK))
            self.assertEqual(f32(models[j][6]), f32(a.HANG_TICKS_PER_LOAD[j]))
        g = next(r for r in rows if r[0] == "g")
        self.assertEqual([f32(g[1]), f32(g[2])], [f32(a.GRAVITY_M_S2), f32(a.RAD_PER_TICK)])
        xyz = [[f32(v) for v in r[1:]] for r in rows if r[0] == "xyz"]
        self.assertEqual(xyz, [[f32(v) for v in p] for p in a.GRAVITY_JOINT_XYZ])
        masses = [r[1:] for r in rows if r[0] == "mass"]
        self.assertEqual([int(r[0]) for r in masses], [f for f, _m, _c in a.GRAVITY_LINK_MASSES])
        self.assertEqual([[f32(v) for v in r[1:]] for r in masses],
                         [[f32(m)] + [f32(c) for c in com] for _f, m, com in a.GRAVITY_LINK_MASSES])
        rot = {(int(r[1]), int(r[2]), int(r[3])): f32(r[4]) for r in rows if r[0] == "rot"}
        for i in range(5):
            for j in range(3):
                for k in range(3):
                    self.assertEqual(rot[(i, j, k)], f32(a.GRAVITY_FIXED_ROT[i][j][k]))
        self.assertEqual([[f32(v) for v in r[1:]] for r in rows if r[0] == "axis"], [[0.0, 0.0, -1.0]] * 5)
        self.assertEqual([f32(v) for v in next(r for r in rows if r[0] == "torque_axis")[1:]], [0.0, 0.0, -1.0])


# ── the gravity model ───────────────────────────────────────────────────────
def seeded_poses(seed, count):
    r = SplitMix64(seed)
    lim = spec.JOINT_LIMITS_RAD[:5]
    return [tuple(r.between(round(lo * 1e6), round(hi * 1e6)) / 1e6 for lo, hi in lim) for _ in range(count)]


class GravityModel(unittest.TestCase):
    POSES = None

    @classmethod
    def setUpClass(cls):
        cls.g = driver_geometry()
        cls.POSES = [HOME_Q, OBSERVATION_Q] + seeded_poses(SEED_5000, 5000)

    def test_the_reference_is_the_driver_bit_for_bit(self):
        for q in self.POSES:
            tau = ref.gravity_tau(q)
            self.assertEqual(tau[1:4], self.g.limp_gravity_torques(q), q)
            self.assertEqual((tau[0], tau[4]), (0.0, 0.0))

    def test_home_and_the_observation_pose(self):
        # main spec §12 P7: HOME (0.934, −2.211, −0.413) N·m, the observation pose (−2.350, 0.560, −0.348).
        self.assertEqual(tuple(round(t, 3) for t in ref.gravity_tau(HOME_Q)[1:4]), (0.934, -2.211, -0.413))
        self.assertEqual(tuple(round(t, 3) for t in ref.gravity_tau(OBSERVATION_Q)[1:4]), (-2.35, 0.56, -0.348))

    def test_c_matches_driver_limp_gravity_torques(self):
        hostbuild.need_compiler(self)
        rows = []
        for q in self.POSES:
            q_urad = [round(v * 1e6) for v in q]
            tau = self.g.limp_gravity_torques(tuple(v / 1e6 for v in q_urad))
            rows.append(q_urad + [0] + [round(t * 1e9) for t in tau] + [0])
        verdicts = Fnv1a()
        for _row in rows:
            verdicts.mix(0)                                 # every pose within the tolerance
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "gravity.json")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(f'{{\n"family": "gravity",\n"hash": "{verdicts.hex()}",\n"poses": [\n'
                         + ",\n".join(json.dumps(r, separators=(",", ":")) for r in rows) + "\n]\n}\n")
            for flags in ((), ("-funsigned-char",)):
                with self.subTest(flags=flags):
                    got = run_family("gravity", path, flags=flags)
                    self.assertEqual(got["rc"], 0, got["stdout"][-2000:] + got["stderr"][-2000:])
                    self.assertEqual((got["cases"], got["mismatches"]), (5002, 0))
                    self.assertLessEqual(got["worst"], TAU_TOL_NNM)
                    print(f"\nGravityModel: float32 port vs the driver over 5 002 poses, worst |Δτ| = "
                          f"{got['worst']} nN·m (tolerance {TAU_TOL_NNM})", file=sys.stderr)

    def test_the_committed_gravity_vectors(self):
        hostbuild.need_compiler(self)
        with open(os.path.join(VECTORS, "gravity.json"), encoding="utf-8") as fh:
            text = fh.read()
        self.assertEqual(gcv.render_gravity(), text)
        doc = json.loads(text)
        self.assertEqual(doc["poses"][0][:5], [0, 640000, 640000, 0, 0])
        self.assertEqual(doc["count"], 2 + 32 + 256)
        got = run_family("gravity", os.path.join(VECTORS, "gravity.json"))
        self.assertEqual((got["rc"], got["cases"], got["mismatches"]), (0, doc["count"], 0), got["stderr"][-2000:])
        self.assertEqual(got["hash"], doc["hash"], "the file's hash is the run's: every verdict 0")
        with tempfile.TemporaryDirectory() as tmp:          # a file whose hash is not the verdicts' fails the run
            wrong = os.path.join(tmp, "gravity.json")
            with open(wrong, "w", encoding="utf-8") as fh:
                fh.write(text.replace(f'"hash": "{doc["hash"]}"', '"hash": "00000000"'))
            self.assertNotEqual(run_family("gravity", wrong)["rc"], 0)


# ── the detector ────────────────────────────────────────────────────────────
class DetectorVectors(unittest.TestCase):
    def setUp(self):
        hostbuild.need_compiler(self)

    def test_the_committed_vectors_are_the_references(self):
        with open(os.path.join(VECTORS, "detector.json"), encoding="utf-8") as fh:
            self.assertEqual(gcv.render_detector(), fh.read())

    def test_the_c_detector_equals_the_reference(self):
        with open(os.path.join(VECTORS, "detector.json"), encoding="utf-8") as fh:
            doc = json.load(fh)
        for flags in ((), ("-funsigned-char",)):
            with self.subTest(flags=flags):
                got = run_family("collision", os.path.join(VECTORS, "detector.json"), flags=flags)
                self.assertEqual(got["rc"], 0, got["stdout"][-2000:] + got["stderr"][-2000:])
                self.assertEqual((got["cases"], got["mismatches"], got["hash"]), (doc["count"], 0, doc["hash"]))
                print(f"\nDetectorVectors: worst residual |Δr| = {got['worst']}·10⁻³ load units", file=sys.stderr)

    def test_every_edge_case_is_in_the_vectors(self):
        """The scenarios name what they cover; a scenario that lost its outcome is caught here."""
        trips = []
        for s in gcv.scenario_sequences():
            det, first = ref.Detector(gcv.MODELS[s.model_index]), None
            for k, cy in enumerate(s.cycles):
                out = det.step(cy["pos"], cy["vel"], cy["load"], cy["status"], cy["torqued"], cy["missed"])
                if out.trip and first is None:
                    first = (k, out.trip, out.overload)
            trips.append(first)
        self.assertEqual(trips[0], None, "at rest")
        self.assertEqual(trips[1:6], [(17, 1 << j, 0) for j in range(5)], "a contact from cycle 3 trips at its 15th")
        self.assertEqual(trips[6], (29, 4, 0), "a debounce reset restarts the count")
        self.assertEqual(trips[7:11], [(14, 2, 0), (14, 2, 0), None, None], "the gate: ±32 steps/s in, ±33 out")
        self.assertEqual(trips[11], (22, 2, 0), "one cycle past the gate restarts the count")
        self.assertEqual(trips[12:14], [(14, 1, 0), None], "ω changes sign inside the gate")
        self.assertEqual(trips[14], (14, 8, 0), "friction at any speed with ω0 = 0")
        self.assertEqual(trips[15:20], [(14, 1, 0), (14, 1, 0), None, (14, 16, 0), None], "|r| = θ is a candidate")
        self.assertEqual(trips[20:25], [(2, 8, 8), None, None, None, (0, 8, 8)], "the overload bit")
        self.assertEqual(trips[25:27], [None, (14, 2, 0)], "the claw is never judged; its dropouts change nothing")
        self.assertEqual(trips[27], (14, 2, 0), "another joint's missed reply: judged on its last position")
        self.assertEqual(trips[28:30], [None, (14, 2, 0)], "a limp joint is not judged")
        self.assertEqual(trips[34], (17, 2, 0), "its own reply missed STALE cycles: the count paused, held")
        self.assertEqual(trips[35], (28, 2, 0), "missed STALE + 1 cycles: restarted at the last of them")
        self.assertEqual(trips[36], (14, 2, 0), "joint 4's position STALE cycles old still feeds the model")
        self.assertEqual(trips[37], (16, 2, 0), "older: joint 2 pauses those cycles and keeps its count")
        self.assertEqual(trips[38], (14, 0x11, 0), "joints 1 and 5 carry no gravity torque: never paused")
        self.assertEqual(trips[39], (16, 2, 0), "after a reset a joint not yet seen is older than any")
        self.assertEqual(trips[40], (14, 2, 0), "joint 4 last read at the gate (32 steps/s): its position feeds")
        self.assertEqual(trips[41], (16, 2, 0), "last read beyond the gate (33): joint 2 pauses while it is stale")
        self.assertEqual(trips[42], None, "two contacts 0.9 s apart, joint 3 silent between: the count restarted")
        self.assertEqual(trips[43], (17, 2, 0), "STALE paused cycles in a row: the count held")
        self.assertEqual(trips[44], (28, 2, 0), "one more: restarted at the last of them")


class HoldVectors(unittest.TestCase):
    """The hold at the measured position: neither pressing on nor sinking (coordinator 2026-12-25)."""

    def test_the_committed_vectors_are_the_references(self):
        with open(os.path.join(VECTORS, "hold.json"), encoding="utf-8") as fh:
            self.assertEqual(gcv.render_hold(), fh.read())

    def test_the_c_hold_equals_the_reference(self):
        hostbuild.need_compiler(self)
        with open(os.path.join(VECTORS, "hold.json"), encoding="utf-8") as fh:
            doc = json.load(fh)
        for flags in ((), ("-funsigned-char",)):
            with self.subTest(flags=flags):
                got = run_family("hold", os.path.join(VECTORS, "hold.json"), flags=flags)
                self.assertEqual((got["rc"], got["cases"], got["mismatches"], got["hash"]), (0, doc["count"], 0, doc["hash"]), got["stdout"][-2000:] + got["stderr"][-2000:])

    def test_what_it_says(self):
        pos, goal, full = list(gcv.HOME_TICKS), [p + 60 for p in gcv.HOME_TICKS], 0x3F
        tau = ref.gravity_tau(ref.joint_angles(pos))
        hang = [round(ref.COMPILED.hang[j] * ref.COMPILED.a[j] * tau[j]) for j in range(5)] + [0]
        self.assertGreater(hang[2], 30, "joint 3 carries the arm at HOME: its goal lies above it")
        self.assertEqual((hang[0], hang[4]), (0, 0))
        self.assertEqual(ref.hold_goals(pos, goal, full, 0, fitted=True), [p + h for p, h in zip(pos, hang)])
        self.assertEqual(ref.hold_goals(pos, goal, full, 0, fitted=False), pos, "a model nobody has fitted would lift it")
        self.assertEqual(ref.hold_goals(pos, goal, full, 0x20, fitted=True), [*(p + h for p, h in zip(pos[:5], hang)), goal[5]], "the claw is no part of the pose")
        self.assertEqual(ref.hold_goals(pos, goal, full, 0x08, fitted=True), [*pos[:3], goal[3], *pos[4:]], "without the whole pose no hang")
        lo, hi = spec.SETPOINT_WINDOWS[2]
        for at, held in ((hi - 1, hi), (hi, hi), (hi + 5, hi + 5), (lo - 3, None)):
            got = ref.hold_goals([*pos[:2], at, *pos[3:]], goal, full, 0, ref.Model(*((0.0,) * 5 for _ in range(3)), (0.0, 0.0, -400.0, 0.0, 0.0), (1.0,) * 5, (0,) * 5,
                                 (0.0, 0.0, -0.1, 0.0, 0.0)), True)[2]
            self.assertEqual(got, at + 40 if held is None else held, "never out of its window by itself; a reading outside it stays")


class TheBoardsComparison(unittest.TestCase):
    def test_fwbuild_accepts_the_collision_families(self):
        # B09's --qemu-vectors compares each family's run with its file's hash and count (fwbuild.compare_vector_runs):
        # the files carry them, and the host runner's output passes that comparison.
        hostbuild.need_compiler(self)
        loader = importlib.util.spec_from_file_location("_fwbuild_b16", FWBUILD)
        fw = importlib.util.module_from_spec(loader)
        loader.loader.exec_module(fw)
        binary = hostbuild.build_kernel_vectors()
        files, text = {}, []
        for family, name in FILES.items():
            path = os.path.join(VECTORS, name)
            with open(path, encoding="utf-8") as fh:
                files[family] = json.load(fh)
            out = hostbuild.run(binary, family, path)
            self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
            text.append(out.stdout)
        run = fw.parse_vector_run("".join(text))
        self.assertEqual(sorted(run["families"]), sorted(FILES))
        self.assertEqual([p for p in fw.compare_vector_runs(run, run, files) if not p.startswith("unit checks")], [])


class EventWords(unittest.TestCase):
    def test_the_residuals_ride_the_event(self):
        for residuals, overload in (((0.0, 412.4, -301.5, 32767.9, -40000.0), 0),
                                    ((-0.49, 0.5, -0.5, 1.49, -1.5), 0x08), ((300.0,) * 5, 0x1F)):
            data = ref.event_data(residuals, overload)
            self.assertTrue(all(-2 ** 31 <= d < 2 ** 31 for d in data))
            words, got_overload = ref.event_residuals(data)
            self.assertEqual(words, tuple(ref.residual_word(r) for r in residuals))
            self.assertEqual(got_overload, overload)
        self.assertEqual(ref.event_residuals(ref.event_data((0.0, 412.4, -301.5, 32767.9, -40000.0), 0))[0],
                         (0, 412, -302, 32767, -32768))

    def test_the_cores_residual_word_is_the_references(self):
        hostbuild.need_compiler(self)
        values = (0.0, 0.49, 0.5, -0.5, 1.5, -1.5, 2.5, 412.4, -301.5, 299.999, 32767.4, 32767.6, 40000.0, -32768.6,
                  -40000.0)
        program = ('#include <stdio.h>\n#include "collision.h"\nint main(void)\n{\n    static const float v[] = {'
                   + ", ".join(f"{x!r}f" for x in values) + "};\n    unsigned i;\n"
                   "    for (i = 0; i < sizeof v / sizeof v[0]; i++)\n"
                   "        printf(\"%d\\n\", (int)bp_collision_residual_word(v[i]));\n"
                   "    return 0;\n}\n")
        with tempfile.TemporaryDirectory() as tmp:
            src, binary = os.path.join(tmp, "w.c"), os.path.join(tmp, "w")
            with open(src, "w", encoding="utf-8") as fh:
                fh.write(program)
            build = subprocess.run([hostbuild.compiler(), *hostbuild.CFLAGS, "-I", CORE, src,
                                    os.path.join(CORE, "collision.c"), os.path.join(CORE, "gravity.c"), "-o", binary,
                                    *hostbuild.LDLIBS], capture_output=True, text=True)
            self.assertEqual(build.returncode, 0, build.stderr)
            out = hostbuild.run(binary)
        self.assertEqual([int(x) for x in out.stdout.split()], [ref.residual_word(f32(v)) for v in values])


def reference_trips(p_pct, trials, rng):
    """Trip cycles of joint 2 pressed θ + 100 at HOME from cycle 1 (15: no loss) while each servo misses each cycle
    with probability ``p_pct`` %, ``trials`` times, on the reference detector."""
    model = ref.COMPILED
    tau = ref.gravity_tau(ref.joint_angles(gcv.HOME_TICKS))
    rest = [round(ref.predicted_load(model, j, tau[j], 0)) for j in range(5)] + [0]
    pressed = list(rest)
    pressed[1] += round(model.theta[1] + 100.0)
    out = []
    with mock.patch.object(ref, "gravity_tau", functools.lru_cache(maxsize=None)(ref.gravity_tau)):
        for _ in range(trials):
            det = ref.Detector()
            det.step(gcv.HOME_TICKS, (0,) * 6, rest, (0,) * 6, 0x3F, 0)        # a whole reading before the press
            cycles = 0
            while True:
                cycles += 1
                missed = sum(1 << s for s in range(6) if rng.below(100) < p_pct)
                if det.step(gcv.HOME_TICKS, (0,) * 6, pressed, (0,) * 6, 0x3F, missed).trip:
                    out.append(cycles)
                    break
    return out


def percentile(values, q):
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, math.ceil(q * len(ordered)) - 1)]


class Dropout(unittest.TestCase):
    """The missed-reply rule (owner decision 2026-12-14) on the reference detector."""

    def test_a_position_stale_cycles_old_moves_the_prediction_little(self):
        # A joint last read within the gate (32 steps/s) is behind its position STALE cycles old by 3 × 10 ms × 32
        # steps/s = 0.96 steps at constant speed (one tick), plus what it accelerated meanwhile, a·(30 ms)²/2. Over
        # HOME, the observation pose and 3 000 seeded poses, that lag on every joint at once (each joint's change
        # summed: the first-order bound) moves a·τ of joints 2–4 by at most 2.1 load units at constant speed, 6.7 at
        # Acceleration 50 (today's register), 25.9 at 254 and 38.8 at the simulated motor's 60 rad/s², all far below
        # θ ≥ 100 (b6_fit's floor). A joint last read faster is not used at all (the next test).
        self.assertLessEqual(math.ceil(spec.COLLISION_STALE_CYCLES * ref.GATE_STEPS / spec.LOOP_HZ), 1)
        poses = [HOME_Q, OBSERVATION_Q] + seeded_poses(0xB16_5A1E, 3000)

        def worst(delta_rad):
            best = 0.0
            for q in poses:
                t0 = ref.gravity_tau(q)
                bound = [0.0] * 5
                for k in range(5):
                    steps = []
                    for sign in (-1.0, 1.0):
                        moved = list(q)
                        moved[k] += sign * delta_rad
                        t1 = ref.gravity_tau(moved)
                        steps.append([abs(spec.COLLISION_A[j] * (t1[j] - t0[j])) for j in range(5)])
                    for j in (1, 2, 3):
                        bound[j] += max(steps[0][j], steps[1][j])
                best = max(best, max(bound))
            return best

        t = spec.COLLISION_STALE_CYCLES / spec.LOOP_HZ
        motor = fs.INNER_LOOPS["nominal"]["am_rad_s2"] / spec.RAD_PER_TICK       # steps/s²
        got = {}
        for name, ticks, bound in (("constant speed", 1.0, 2.1),
                                   ("Acceleration 50", ref.GATE_STEPS * t + spec.ACCELERATION_TELEOP * 100 * t * t / 2,
                                    6.8),
                                   ("Acceleration 254", ref.GATE_STEPS * t + 254 * 100 * t * t / 2, 26.0),
                                   ("the motor's 60 rad/s²", ref.GATE_STEPS * t + motor * t * t / 2, 38.9)):
            with self.subTest(case=name):
                got[name] = worst(ticks * spec.RAD_PER_TICK)
                self.assertLessEqual(got[name], bound)
                self.assertLess(got[name], 100.0, "far below the lowest θ a fit may propose")
        print("\nDropout: a position STALE cycles old moves a·τ by ≤ "
              + ", ".join(f"{v:.2f} ({k})" for k, v in got.items()), file=sys.stderr)

    def test_a_stale_joint_faster_than_the_gate_pauses_the_model(self):
        # The cases the bound above does not cover (a joint 3 cycles stale at 1 rad/s: up to 41 load units, at the
        # goal-speed cap: up to 178) never reach a judgement: a stale position feeds the model only when its joint's
        # last known speed was within the gate (coordinator's decision 2026-12-14). Joints 2–4 pause (no count),
        # joints 1 and 5 carry no gravity torque and stay judged.
        tau = ref.gravity_tau(ref.joint_angles(gcv.HOME_TICKS))
        rest = [round(ref.predicted_load(ref.COMPILED, j, tau[j], 0)) for j in range(5)] + [0]
        pressed = list(rest)
        pressed[1] += 400
        fast = (round(1.0 / spec.RAD_PER_TICK), spec.GOAL_SPEED_CAP_STEPS)
        for speed, used in ((0, True), (ref.GATE_STEPS, True), (-ref.GATE_STEPS, True), (ref.GATE_STEPS + 1, False),
                            (fast[0], False), (-fast[1], False)):
            with self.subTest(last_speed_steps=speed):
                det = ref.Detector()
                vel = [0] * 6
                vel[2] = speed
                for _ in range(5):                          # five candidates on joint 2, joint 3 read at `speed`
                    det.step(gcv.HOME_TICKS, vel, pressed, (0,) * 6, 0x3F, 0)
                out = det.step(gcv.HOME_TICKS, (0,) * 6, pressed, (0,) * 6, 0x3F, 0x04)   # joint 3 missed
                self.assertEqual(bool(out.judged & 0x02), used)
                self.assertEqual(out.judged & 0x11, 0x11, "joints 1 and 5 are judged either way")
                self.assertEqual(det.count[1], 6 if used else 5, "a pause holds the count")
        self.assertEqual(fast, (652, 2840), "1 rad/s and the goal-speed cap, in steps/s")

    def test_a_pause_is_bounded_like_a_missed_reply(self):
        # The verifier's case: a 10-cycle press, joint 3 (last read at 652 steps/s) silent for 90 cycles, a 5-cycle
        # press. Joints 2–4 pause while joint 3's position is unusable, and more than STALE paused cycles in a row
        # restart their count, the bound a joint's own missed replies have (coordinator's decision 2026-12-14): two
        # short contacts 0.9 s apart are not one trip.
        tau = ref.gravity_tau(ref.joint_angles(gcv.HOME_TICKS))
        rest = [round(ref.predicted_load(ref.COMPILED, j, tau[j], 0)) for j in range(5)] + [0]
        pressed = list(rest)
        pressed[1] += 400
        for silent, count_after in ((90, 0), (ref.STALE + 1, 0), (ref.STALE, 10)):
            with self.subTest(silent_cycles=silent):
                det = ref.Detector()
                for _ in range(10):
                    det.step(gcv.HOME_TICKS, (0, 0, 652, 0, 0, 0), pressed, (0,) * 6, 0x3F, 0)
                for _ in range(silent):
                    self.assertFalse(det.step(gcv.HOME_TICKS, (0,) * 6, pressed, (0,) * 6, 0x3F, 0x04).judged & 0x0A)
                self.assertEqual(det.count[1], count_after, "more than STALE paused cycles restart, STALE hold")
                trips = [det.step(gcv.HOME_TICKS, (0,) * 6, pressed, (0,) * 6, 0x3F, 0).trip for _ in range(5)]
                self.assertEqual(any(trips), count_after + 5 >= DEBOUNCE)

    def test_the_monte_carlo(self):
        # Seeded, so exact: (median, 99th percentile) of the trip cycles of 2 000 trials per loss rate. The debounce is
        # never shortened (≥ 15 cycles = 150 ms in every trial).
        rng = SplitMix64(0xB16_D20C)
        got = {}
        for p_pct in DROPOUT_LOSS_PCT:
            trips = reference_trips(p_pct, 2000, rng)
            self.assertGreaterEqual(min(trips), DEBOUNCE)
            got[p_pct] = (percentile(trips, 0.5), percentile(trips, 0.99))
        print(f"\nDropout Monte Carlo (trip cycles, median / 99 %): {got}", file=sys.stderr)
        self.assertEqual(got, DROPOUT_MONTE_CARLO)


class Mutants(unittest.TestCase):
    """Each listed mutant of core/collision.c and core/gravity.c fails at least one vector (D-B15)."""

    # number → (what it changes, the family that must catch it)
    MUTANTS = {
        160: ("|r| > θ for ≥", "collision"),
        161: ("|vel| < gate for ≤", "collision"),
        162: ("the debounce one cycle short", "collision"),
        163: ("the debounce one cycle long", "collision"),
        164: ("the overload bit ignored", "collision"),
        165: ("the claw's overload bit trips", "collision"),
        166: ("the claw's load is judged", "collision"),
        167: ("a position older than STALE cycles still feeds the model", "collision"),
        168: ("a missing claw pauses the joints with a gravity torque", "collision"),
        169: ("friction from |vel| ≥ ω0", "collision"),
        170: ("the friction sign flipped", "collision"),
        171: ("a limp joint judged", "collision"),
        172: ("SETPOINT armed without its bit", "collision"),
        173: ("STOPPING outside PROGRAM", "collision"),
        174: ("a link's own mass left out of its joint's torque", "gravity"),
        175: ("the torque's sign flipped", "gravity"),
        176: ("TELEOP armed only with a bit", "collision"),
        193: ("a model nobody has fitted armed in TELEOP", "collision"),
        179: ("a joint's own missed reply restarts its count at once", "collision"),
        180: ("the restart one missed cycle early", "collision"),
        181: ("the model reads a missed joint's reply instead of its last answer", "collision"),
        182: ("joints 1 and 5 pause with the joints that have a gravity torque", "collision"),
        183: ("a reset leaves every joint's position fresh", "collision"),
        184: ("a pause on an old position restarts the count", "collision"),
        190: ("a stale position of a joint read beyond the gate still feeds the model", "collision"),
        192: ("a pause on another joint's position never restarts the count", "collision"),
        195: ("the hold takes the bare reading, and the arm sinks", "hold"),
        196: ("the hang of a model nobody has fitted, and the arm rises", "hold"),
        197: ("the hang of a pose of which a joint did not answer", "hold"),
        198: ("a hang takes the goal out of the window", "hold"),
        199: ("a reading outside its window is pulled into it", "hold"),
    }

    def test_the_unmutated_core_passes(self):
        hostbuild.need_compiler(self)
        for family, name in FILES.items():
            got = run_family(family, os.path.join(VECTORS, name), defines=("BP_MUTANT=0",))
            self.assertEqual((got["rc"], got["mismatches"]), (0, 0), got["stderr"][-2000:])

    def test_every_mutant_fails_a_vector(self):
        hostbuild.need_compiler(self)
        for number, (what, family) in self.MUTANTS.items():
            with self.subTest(mutant=number, what=what):
                got = run_family(family, os.path.join(VECTORS, FILES[family]), defines=(f"BP_MUTANT={number}",))
                self.assertGreaterEqual(got["mismatches"] or 0, 1, got["stdout"][-500:])
                self.assertNotEqual(got["rc"], 0)

    def test_a_production_build_needs_a_fitted_model(self):
        # No production firmware carries the design values: collision.c refuses to compile for BP_VARIANT prod (1)
        # outside the host builds until COLLISION_FIT_RECORD names a B6 record; the bench variant (2), on which B6
        # runs before any fit, compiles.
        hostbuild.need_compiler(self, "the scratch build of a fitted arm spec")

        def compile_collision(core, variant):
            with tempfile.TemporaryDirectory() as tmp:
                return subprocess.run([hostbuild.compiler(), "-std=c11", "-c", f"-DBP_VARIANT={variant}", "-I", core,
                                       os.path.join(core, "collision.c"), "-o", os.path.join(tmp, "x.o")],
                                      capture_output=True, text=True)

        self.assertIsNone(arm_spec.COLLISION_FIT_RECORD, "the design values until B6")
        prod = compile_collision(CORE, 1)
        self.assertNotEqual(prod.returncode, 0)
        self.assertIn("a production build needs the collision stop fitted from a B6 record", prod.stderr)
        self.assertEqual(compile_collision(CORE, 2).returncode, 0, "the bench variant builds")
        fitted = _scratch_tree(self, FIT)
        done = compile_collision(os.path.join(fitted, "native", "firmware", "core"), 1)
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_a_mutant_cannot_reach_a_firmware_build(self):
        # Without BP_HOST_BUILD a mutant does not compile (the #error guard of each file that carries B16's mutants).
        hostbuild.need_compiler(self)
        with tempfile.TemporaryDirectory() as tmp:
            for source in ("collision.c", "gravity.c", "kernel.c"):
                with self.subTest(source=source):
                    done = subprocess.run([hostbuild.compiler(), "-std=c11", "-c", "-DBP_MUTANT=185", "-DBP_VARIANT=1",
                                           "-DBP_TRACKER=0", "-I", CORE, os.path.join(CORE, source), "-o",
                                           os.path.join(tmp, "x.o")], capture_output=True, text=True)
                    self.assertNotEqual(done.returncode, 0)
                    self.assertIn("BP_MUTANT is for the host mutant tests only", done.stderr)
            done = subprocess.run([hostbuild.compiler(), "-std=c11", "-c", "-DBP_TEST_FITTED=1", "-DBP_VARIANT=1", "-DBP_TRACKER=0", "-I", CORE,
                                   os.path.join(CORE, "kernel.c"), "-o", os.path.join(tmp, "x.o")], capture_output=True, text=True)
            self.assertNotEqual(done.returncode, 0, "nor does anything but the arm spec say that the model is fitted")
            self.assertIn("BP_TEST_FITTED is for the host tests only", done.stderr)

    def test_the_joint_signs_have_teeth_under_a_flipped_sign(self):
        """Mutants 177 (the prediction without the joint sign) and 178 (the gravity model's angles without it) change
        nothing while every sign is +1 (today). An arm spec whose joint 2 turns the other way (a new arm spec and
        re-provisioning, D-B9) renders its own vectors, which the core passes and each mutant fails."""
        hostbuild.need_compiler(self, "the scratch build of a flipped sign")
        root = _scratch_tree(self, ("JOINT_SIGNS = (1, 1, 1, 1, 1, 1)", "JOINT_SIGNS = (1, -1, 1, 1, 1, 1)"),
                             driver=("_DEFAULT_SIGNS = (1, 1, 1, 1, 1, 1)", "_DEFAULT_SIGNS = (1, -1, 1, 1, 1, 1)"))
        for mutant, fails in ((0, False), (177, True), (178, True)):
            with self.subTest(mutant=mutant):
                done = subprocess.run([sys.executable, "-c", _SIGN_CHILD, root, str(mutant)], capture_output=True,
                                      text=True, timeout=900)
                self.assertEqual(done.returncode, 0, done.stdout[-2000:] + done.stderr[-2000:])
                mismatches = json.loads(done.stdout.strip().splitlines()[-1])
                self.assertEqual(any(mismatches.values()), fails, mismatches)


# A child interpreter that runs one tree's collision families with mutant ``n`` (0: none): {family: mismatches}.
_SIGN_CHILD = r"""
import json, os, re, sys
root, mutant = sys.argv[1], sys.argv[2]
sys.path.insert(0, os.path.join(root, "native", "firmware", "host"))
import hostbuild
binary = hostbuild.build_kernel_vectors(defines=("BP_MUTANT=" + mutant,))
out = {}
for family, name in (("collision", "detector.json"), ("gravity", "gravity.json"), ("hold", "hold.json")):
    done = hostbuild.run(binary, family, os.path.join(root, "native", "protocol", "vectors", "collision", name))
    m = re.search(r"^family=\S+ cases=\d+ mismatches=(\d+) hash=", done.stdout, re.M)
    out[family] = int(m.group(1)) if m else -1
print(json.dumps(out))
"""


# ── the kernel's stop on the soft board ─────────────────────────────────────
from test_native_kernel_scenarios import KernelCase, first_state_with, stream  # noqa: E402
from test_native_kernel_stops import ORDERS  # noqa: E402

from edubotics_devboard import softboard as S  # noqa: E402
from edubotics_devboard.rig import HOME  # noqa: E402

LATCH = S.LATCH
COLLISION = LATCH["collision"]
ARMED = 1 << 2                      # STATE flags bit 2 detector_armed
SETTLE_US = round(spec.COLLISION_SETTLE_WINDOW_S * 1e6)
RELAX_US = round(spec.COLLISION_RELAX_RESEND_EVERY_S * 1e6)
TAIL_REST_US = round(spec.COLLISION_TAIL_REST_S * 1e6)
TAIL_MAX_US = round(spec.COLLISION_TAIL_MAX_S * 1e6)
DEBOUNCE = spec.COLLISION_DEBOUNCE_CYCLES
# Per mille of full scale pressed on a joint (θ 300); at HOME joint 2 then reads 190 + 400, below the simulator's
# overload threshold (80 % of Max_Torque_Limit 800), so only the residual trips.
CONTACT = 400.0
SCOPE = {"setpoint": 1, "program": 2}
PURPOSES = ("program", "sync_glide", "recovery", "jog", "replay", "home", "rest")


DROPOUT_LOSS_PCT = (1, 5, 10, 20)   # per servo and cycle, after the in-cycle retry (the verifier's Monte Carlo)
DROPOUT_SOFTBOARD_TRIALS = 50
# p % → (median, 99th percentile) of the trip cycles (10 ms each): Dropout.test_the_monte_carlo's seeded result
DROPOUT_MONTE_CARLO = {1: (15, 16), 5: (16, 19), 10: (17, 20), 20: (19, 36)}


def replayed_trip(states):
    """The index of the first STATE whose reading trips the reference detector (fed the STATEs in order)."""
    det = ref.Detector()
    for i, st in enumerate(states):
        if det.step(st["pos"], st["vel"], st["load"], st["status"], st["torque_mask"], st["missed_mask"]).trip:
            return i
    return None


def contact_cycles(case, r, since, sid=2):
    """(the first STATE cycle that carries the contact on servo ``sid``, the STATE of the trip): the trip's cycle
    counted from the contact's, the contact's own cycle being 1."""
    rest = r.states()[since - 1]["load"][sid - 1]
    contact = first_state_with(r, since, lambda st: abs(st["load"][sid - 1] - rest) > 300)
    trip = first_state_with(r, since, lambda st: st["latch_mask"] & COLLISION)
    case.assertIsNotNone(contact, "the contact never showed in a STATE")
    return contact, trip


class CollisionCase(KernelCase):
    """The stop as it works once B6 has fitted its model (``BP_TEST_FITTED``); ``Unfitted`` has the one of today."""

    def energised(self, bus=None, defines=(), fitted=True, **kw):
        return super().energised(bus, defines=(*defines, *(("BP_TEST_FITTED=1",) if fitted else ())), **kw)

    def held(self, mode, scope=0, settle=True, defines=()):
        """An energised rig in TELEOP (1) or SETPOINT (2) at HOME, CONFIG key 1 = ``scope`` first, streaming at 30 Hz
        until the settle window has passed."""
        r = self.energised(fs.v1_arm(present=HOME), defines=defines)
        if scope:
            self.assertEqual(r.do("CONFIG", key=1, reserved=0, value=scope), "ok")
        self.assertEqual(r.do("MODE", mode=mode, reserved=0), "ok")
        if settle:
            stream(r, HOME, SETTLE_US + 100_000)
        return r

    def moving(self, scope=0, purpose=0, span_us=4_000_000, defines=()):
        """An energised rig MOVING along a long TRAJ that holds HOME, past its settle window."""
        r = self.energised(fs.v1_arm(present=HOME), defines=defines)
        if scope:
            self.assertEqual(r.do("CONFIG", key=1, reserved=0, value=scope), "ok")
        self.assertEqual(r.do("TRAJ", flags=0, purpose=purpose, start_at_us=0,
                              points=[{"t_us": 0, "tick": list(HOME)}, {"t_us": span_us, "tick": list(HOME)}]), "ok")
        r.run_us(SETTLE_US + 100_000)
        self.assertEqual(r.state, "moving")
        return r

    def latch_then_contact(self, cause, defines=()):
        """TELEOP at HOME pressed on joint 2 while ``cause`` ends it: the stop key pressed with the contact, or the
        contact beginning 50 ms before the silent stream times out (TELEOP_LOST). The rig."""
        r = self.held(1, defines=defines)
        if cause == "stop_key":
            r.bus.set_external_load(2, CONTACT)
            r.sb.io0_low = True
            stream(r, HOME, 600_000)
            r.sb.io0_low = False
            r.cycles(5)
        else:
            r.setpoint(HOME)                                # the stream's last frame
            r.run_us(spec.T_STREAM_US - 50_000)
            r.bus.set_external_load(2, CONTACT)
            r.run_us(1_000_000)                             # TELEOP_LOST 50 ms in, the rest of the count in the tail
        return r

    def press(self, r, sid=2, permille=CONTACT, run_us=600_000, q=HOME):
        """Press on servo ``sid`` (an injected load) while the source keeps streaming; the STATE index before."""
        since = len(r.states())
        r.bus.set_external_load(sid, permille)
        if r.state in ("teleop", "setpoint"):
            stream(r, q, run_us)
        else:
            r.run_us(run_us)
        return since


class Detector(CollisionCase):
    def test_contact_trips_within_150ms_in_teleop_only_by_default(self):
        r = self.held(1)
        self.assertTrue(r.last_state()["flags"] & ARMED, "armed in TELEOP")
        since = self.press(r)
        contact, trip = contact_cycles(self, r, since)
        self.assertIsNotNone(trip, "a contact in TELEOP trips")
        self.assertIn(trip["cycle"] - contact["cycle"] + 1, (DEBOUNCE - 1, DEBOUNCE, DEBOUNCE + 1), "cycle 15 ± 1")
        events = r.events("collision")
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["joint_mask"], 0x02)
        residuals, overload = ref.event_residuals(events[0]["data"])
        self.assertEqual(overload, 0)
        self.assertAlmostEqual(residuals[1], CONTACT, delta=2)
        for mode, scope, trips in ((2, 0, False), (2, SCOPE["program"], False), (2, SCOPE["setpoint"], True)):
            with self.subTest(mode="setpoint", scope=scope):
                r = self.held(mode, scope)
                self.assertEqual(bool(r.last_state()["flags"] & ARMED), trips)
                since = self.press(r, run_us=1_000_000)
                contact, trip = contact_cycles(self, r, since)
                self.assertEqual(trip is not None, trips, "SETPOINT only when CONFIG adds it")
                if trips:
                    self.assertIn(trip["cycle"] - contact["cycle"] + 1, (DEBOUNCE - 1, DEBOUNCE, DEBOUNCE + 1))
                else:
                    self.assertEqual(r.events("collision"), [])
                    self.assertEqual(r.latch, 0)
        with self.subTest(mode="hold"):
            r = self.energised(fs.v1_arm(present=HOME))
            self.press(r, run_us=1_000_000)
            self.assertEqual((r.latch, r.events("collision")), (0, []), "HOLD is never in scope")
            self.assertFalse(r.last_state()["flags"] & ARMED)

    def test_config_cannot_remove_teleop(self):
        r = self.energised(fs.v1_arm(present=HOME))
        for value, result in ((0, "ok"), (4, "out_of_window"), (-1, "out_of_window"), (0x80, "out_of_window"),
                              (SCOPE["program"], "ok"), (0, "ok"), (SCOPE["setpoint"], "ok"), (0, "ok")):
            with self.subTest(value=value):
                self.assertEqual(r.do("CONFIG", key=1, reserved=0, value=value), result)
        self.assertEqual(r.do("MODE", mode=1, reserved=0), "ok")
        stream(r, HOME, SETTLE_US + 100_000)
        self.assertTrue(r.last_state()["flags"] & ARMED, "TELEOP stays in scope whatever CONFIG said")
        since = self.press(r)
        self.assertIsNotNone(contact_cycles(self, r, since)[1])
        # PROGRAM, once added, is not removed by a later CONFIG that names only SETPOINT or nothing
        self.assertEqual(r.do("CLEAR_LATCH", mask=COLLISION), "ok")
        r.bus.set_external_load(2, 0.0)
        self.assertEqual(r.traj([(0, HOME), (4_000_000, HOME)]), "ok")
        r.run_us(SETTLE_US + 100_000)
        since = self.press(r)
        self.assertIsNotNone(contact_cycles(self, r, since)[1], "PROGRAM stays added")

    def test_settle_window_after_mode_entry(self):
        r = self.held(1, settle=False)
        entered = r.now
        r.bus.set_external_load(2, CONTACT)                 # pressed from the entry on
        stream(r, HOME, SETTLE_US + 400_000)
        trip = first_state_with(r, 0, lambda st: st["latch_mask"] & COLLISION)
        self.assertIsNotNone(trip)
        armed = first_state_with(r, 0, lambda st: st["flags"] & ARMED)
        self.assertGreaterEqual(armed["board_us"] - entered, SETTLE_US - 10_000, "disarmed for 0.5 s after the entry")
        self.assertLess(armed["board_us"] - entered, SETTLE_US + 20_000)
        self.assertIn(trip["cycle"] - armed["cycle"] + 1, (DEBOUNCE - 1, DEBOUNCE, DEBOUNCE + 1),
                      "the count starts only once the window has passed")
        entry = first_state_with(r, 0, lambda st: st["kernel_state"] == S.STATE["teleop"])
        self.assertEqual(armed["cycle"] - entry["cycle"], SETTLE_US // 10_000, "0.5 s: 50 cycles, not 51")

    def test_the_stop_judges_before_the_cycles_commands(self):
        # §5.2: the guards run before the cycle's commands. A TORQUE_OFF of joint 2 that arrives for the cycle of the
        # 15th candidate comes after the trip there; one cycle earlier it leaves joint 2 limp, never judged, before
        # any trip (a MODE HOLD would not: TELEOP's tail keeps judging).
        for after, trips in ((DEBOUNCE - 1, True), (DEBOUNCE - 2, False)):
            with self.subTest(torque_off_after_candidates=after):
                r = self.held(1)
                since = len(r.states())
                rest = r.states()[-1]["load"][1]
                r.bus.set_external_load(2, CONTACT)
                while sum(1 for st in r.states()[since:] if abs(st["load"][1] - rest) > 300) < after:
                    r.setpoint(HOME)
                    r.cycles(1)
                r.send("TORQUE_OFF", mask=0x02, reserved=0)
                r.cycles(3)
                self.assertEqual(bool(r.latch & COLLISION), trips)

    def test_a_disarmed_cycle_restarts_the_count(self):
        # 10 candidates, then TELEOP is left and entered again: after the window the count starts from 0, not 10.
        r = self.held(1)
        since = len(r.states())
        rest = r.states()[-1]["load"][1]
        r.bus.set_external_load(2, CONTACT)
        while sum(1 for st in r.states()[since:] if abs(st["load"][1] - rest) > 300) < 10:
            r.setpoint(HOME)
            r.cycles(1)
        self.assertEqual(r.latch, 0)
        self.assertEqual(r.do("MODE", mode=0, reserved=0), "ok")
        self.assertEqual(r.do("MODE", mode=1, reserved=0), "ok")
        entered = len(r.states())
        stream(r, HOME, SETTLE_US + 400_000)
        armed = first_state_with(r, entered, lambda st: st["flags"] & ARMED)
        trip = first_state_with(r, entered, lambda st: st["latch_mask"] & COLLISION)
        self.assertEqual(trip["cycle"] - armed["cycle"] + 1, DEBOUNCE)

    def test_settle_window_after_energise(self):
        # ENERGISE and the MODE TELEOP that follows it in the same cycle: nothing is judged for 0.5 s, an overload bit
        # included, then the overload trips at once.
        r = self.energised(fs.v1_arm(present=HOME))
        r.bus.force_status_bits(4, 0x20)
        r.send("ENERGISE")
        r.send("MODE", mode=1, reserved=0)
        r.cycles(1)
        energised = r.now
        stream(r, HOME, SETTLE_US + 200_000)
        trip = first_state_with(r, 0, lambda st: st["latch_mask"] & COLLISION)
        self.assertIsNotNone(trip)
        self.assertGreaterEqual(trip["board_us"] - energised, SETTLE_US - 20_000)
        self.assertLess(trip["board_us"] - energised, SETTLE_US + 30_000, "the overload bit trips at its first cycle")
        event = r.events("collision")[0]
        self.assertEqual((event["joint_mask"], ref.event_residuals(event["data"])[1]), (0x08, 0x08))

    def clear_latch_window(self, defines=()):
        """PROGRAM added, MOVING: (armed in every cycle after a CLEAR_LATCH that clears nothing, armed in the tail of
        the path the stop key stopped, the disarmed STATEs after a CLEAR_LATCH of its latch there, that clear's
        time)."""
        r = self.moving(SCOPE["program"], defines=defines)
        self.assertTrue(r.last_state()["flags"] & ARMED)
        empty = r.now
        for mask in (0, COLLISION):                         # nothing latched: these clear nothing
            self.assertEqual(r.do("CLEAR_LATCH", mask=mask), "ok")
        r.run_us(100_000)
        kept = all(st["flags"] & ARMED for st in r.states() if st["board_us"] > empty)
        r.sb.io0_low = True                                 # the stop key: latched, the path stops, its tail judged
        r.cycles(4)
        r.sb.io0_low = False
        r.cycles(4)
        self.assertEqual((r.latch, r.state), (LATCH["stop_key"], "hold"))
        in_tail = bool(r.last_state()["flags"] & ARMED)
        self.assertEqual(r.do("CLEAR_LATCH", mask=LATCH["stop_key"]), "ok")
        cleared = r.now
        r.run_us(SETTLE_US + 100_000)
        disarmed = [st for st in r.states() if st["board_us"] > cleared and not st["flags"] & ARMED]
        return kept, in_tail, disarmed, cleared

    def test_settle_window_after_clear_latch(self):
        # A CLEAR_LATCH that clears a latch disarms the stop for its settle window; one that clears nothing changes
        # nothing (it never opens the stop: verifier MINOR 7). Mutant 188 settles on every CLEAR_LATCH.
        kept, in_tail, disarmed, cleared = self.clear_latch_window()
        self.assertTrue(kept, "a CLEAR_LATCH that clears nothing leaves the stop armed")
        self.assertTrue(in_tail, "the stopped path's tail is judged")
        self.assertTrue(disarmed, "clearing a latch settles")
        self.assertLess(disarmed[0]["board_us"] - cleared, 20_000, "from the next cycle")
        with self.subTest(mutant=188):
            self.assertFalse(self.clear_latch_window(defines=("BP_MUTANT=188",))[0])

    def test_settle_window_after_a_program_entry(self):
        # PROGRAM added: a TRAJ from HOLD enters it, and a contact present from the entry waits out the window.
        r = self.energised(fs.v1_arm(present=HOME))
        self.assertEqual(r.do("CONFIG", key=1, reserved=0, value=SCOPE["program"]), "ok")
        r.bus.set_external_load(2, CONTACT)
        r.run_us(200_000)
        self.assertEqual(r.traj([(0, HOME), (4_000_000, HOME)]), "ok")
        entered = r.now
        r.run_us(SETTLE_US + 300_000)
        armed = first_state_with(r, 0, lambda st: st["flags"] & ARMED)
        trip = first_state_with(r, 0, lambda st: st["latch_mask"] & COLLISION)
        self.assertGreaterEqual(armed["board_us"] - entered, SETTLE_US - 20_000)
        self.assertIn(trip["cycle"] - armed["cycle"] + 1, (DEBOUNCE - 1, DEBOUNCE, DEBOUNCE + 1))

    def test_the_event_names_only_the_tripped_joints(self):
        r = self.held(1)
        r.bus.set_external_load(2, CONTACT)
        stream(r, HOME, 80_000)                             # joint 2 is 8 cycles ahead of joint 4
        r.bus.set_external_load(4, CONTACT)
        stream(r, HOME, 200_000)
        trip = first_state_with(r, 0, lambda st: st["latch_mask"] & COLLISION)
        self.assertFalse(trip["flags"] & ARMED, "the trip's own STATE: no longer armed")
        event = r.events("collision")[0]
        self.assertEqual(event["joint_mask"], 0x02, "joint 4 was a candidate, not tripped")
        residuals = ref.event_residuals(event["data"])[0]
        self.assertAlmostEqual(residuals[3], CONTACT, delta=3, msg="every joint's residual rides along")

    def test_overload_bit_trips_at_once_and_the_claw_never(self):
        r = self.held(1)
        r.bus.force_status_bits(6, 0x20)                    # the claw: excluded
        stream(r, HOME, 300_000)
        self.assertEqual(r.latch, 0)
        since = len(r.states())
        r.bus.force_status_bits(3, 0x20)
        stream(r, HOME, 100_000)
        trip = first_state_with(r, since, lambda st: st["latch_mask"] & COLLISION)
        first_bit = first_state_with(r, since, lambda st: st["status"][2] & 0x20)
        self.assertEqual(trip["cycle"], first_bit["cycle"], "the overload bit trips in its own cycle")
        event = r.events("collision")[0]
        self.assertEqual((event["joint_mask"], ref.event_residuals(event["data"])[1]), (0x04, 0x04))

    def test_a_pose_past_the_overload_threshold_trips_by_the_overload_bit(self):
        # Joints 2 and 3 near +π (tick 3967): gravity asks joint 2 for 826 of 1000, past the servo's overload threshold
        # (80 % of Max_Torque_Limit 800); after its protection time (2 s) the servo sets status bit 0x20 and limits
        # its output, and the stop trips on that bit, not on the debounce.
        pose = list(HOME)
        pose[1] = pose[2] = 3967
        r = self.energised(fs.v1_arm(present=pose))
        energised = r.now
        self.assertEqual(r.do("MODE", mode=1, reserved=0), "ok")
        stream(r, pose, 2_600_000, period_us=33_333)
        trip = first_state_with(r, 0, lambda st: st["latch_mask"] & COLLISION)
        bit = first_state_with(r, 0, lambda st: st["status"][1] & 0x20)
        self.assertIsNotNone(trip)
        self.assertEqual(trip["cycle"], bit["cycle"], "the overload bit trips in its own cycle")
        self.assertGreaterEqual(trip["board_us"] - energised, 1_900_000, "the servo's protection time")
        event = r.events("collision")[0]
        self.assertEqual((event["joint_mask"], ref.event_residuals(event["data"])[1]), (0x02, 0x02))

    def test_another_joints_dropout_keeps_the_count(self):
        # The verifier's 5-s case: joint 2 pressed to 590 (190 + 400) while joint 4 loses every 10th reply. Joint 2 is
        # judged on joint 4's last position (one cycle old) and trips at its 15th candidate.
        r = self.held(1)
        since = len(r.states())
        r.bus.set_external_load(2, CONTACT)
        for _ in range(50):
            stream(r, HOME, 90_000)
            r.bus.drop_replies(4, count=2, addr=56)         # the cycle's read and its in-cycle retry
            stream(r, HOME, 10_000)
        contact, trip = contact_cycles(self, r, since)
        self.assertIsNotNone(trip, "a pressed joint trips while another joint's replies come and go")
        self.assertIn(trip["cycle"] - contact["cycle"] + 1, (DEBOUNCE - 1, DEBOUNCE, DEBOUNCE + 1))
        self.assertTrue(any(st["missed_mask"] & 0x08 for st in r.states()[since:]), "joint 4 did miss")
        self.assertEqual(r.events("collision")[0]["joint_mask"], 0x02)

    def test_an_own_dropout_pauses_the_count_and_a_long_one_restarts_it(self):
        for missed, trip_at in ((1, DEBOUNCE + 1), (spec.COLLISION_STALE_CYCLES, DEBOUNCE + 3),
                                (spec.COLLISION_STALE_CYCLES + 1, 10 + spec.COLLISION_STALE_CYCLES + 1 + DEBOUNCE)):
            with self.subTest(missed_in_a_row=missed):
                r = self.held(1)
                since = len(r.states())
                r.bus.set_external_load(2, CONTACT)
                for k in range(60):
                    if k == 10:                             # after 10 candidates: joint 2's own replies lost
                        r.bus.drop_replies(2, count=2 * missed, addr=56)
                    if k % 3 == 0:
                        r.setpoint(HOME)
                    r.cycles(1)
                states = r.states()[since:]
                trip = next((i for i, st in enumerate(states) if st["latch_mask"] & COLLISION), None)
                self.assertIsNotNone(trip, "the pressed joint trips")
                self.assertEqual(sum(1 for st in states[:trip + 1] if st["missed_mask"] & 0x02), missed)
                self.assertEqual(trip + 1, trip_at, "paused cycles never count; more than STALE restart")

    def test_dropout_trip_times_equal_the_reference(self):
        # The Monte Carlo on the soft board: each servo loses each cycle's reply (and its retry) with probability p;
        # every trial's trip is the reference detector's on the same STATEs, cycle for cycle, and never earlier than
        # the debounce (150 ms). The trip-time statistics of the rule are Dropout.test_the_monte_carlo's.
        rng = SplitMix64(0xB16_D20B)
        r = self.held(1)
        for p_pct in DROPOUT_LOSS_PCT:
            trips = []
            for _trial in range(DROPOUT_SOFTBOARD_TRIALS):
                start = len(r.states()) - 8                 # a whole reading: every age 0, every count 0 there
                since = len(r.states())
                r.bus.set_external_load(2, CONTACT)
                for k in range(400):
                    for sid in range(1, 7):
                        if rng.below(100) < p_pct:
                            r.bus.drop_replies(sid, count=2, addr=56)
                    if k % 3 == 0:
                        r.setpoint(HOME)
                    r.cycles(1)
                    if r.latch & COLLISION:
                        break
                states = r.states()
                trip = next((i for i in range(since, len(states)) if states[i]["latch_mask"] & COLLISION), None)
                self.assertIsNotNone(trip, f"the pressed joint trips at p = {p_pct} %")
                self.assertEqual(replayed_trip(states[start:trip + 1]) + start, trip, f"p = {p_pct} %")
                trips.append(trip - since + 1)
                r.bus.set_external_load(2, 0.0)
                r.cycles(4)                                 # the trip's drops are spent
                self.assertEqual(r.do("CLEAR_LATCH", mask=COLLISION), "ok")
                self.assertEqual(r.do("MODE", mode=1, reserved=0), "ok")
                stream(r, HOME, SETTLE_US + 100_000)
            self.assertGreaterEqual(min(trips), DEBOUNCE, f"never shorter than the debounce at p = {p_pct} %")
            print(f"\nDropout on the soft board, p = {p_pct} %: trip after median {sorted(trips)[len(trips) // 2]}, "
                  f"max {max(trips)} cycles ({len(trips)} trials)", file=sys.stderr)

    def test_program_scope_follows_the_compiled_constant(self):
        hostbuild.need_compiler(self, "the scratch build of the compiled scope")
        today = _scope_child(_REPO)
        fitted = _scope_child(_scratch_tree(self, FIT))
        compiled = _scope_child(_scratch_tree(self, FIT, ('COLLISION_SCOPE_COMPILED = ("teleop",)', 'COLLISION_SCOPE_COMPILED = ("teleop", "program")')))
        # The record's name in the arm spec arms TELEOP, and nothing else does: no switch of a build, no CONFIG, no word of the host.
        self.assertFalse(today["teleop"]["tripped"], "a model nobody has fitted is armed in no motion by itself")
        for build in (fitted, compiled):
            self.assertTrue(build["teleop"]["tripped"], "fitted: armed, and nobody asked")
            self.assertEqual(build["teleop"]["event_mask"], 0x02)
        self.assertNotEqual(fitted["arm_spec_hash"], today["arm_spec_hash"], "the board says whether its model is fitted")
        for purpose in PURPOSES:
            with self.subTest(build="('teleop', 'program')", purpose=purpose):
                got = compiled["moving"][purpose]
                self.assertTrue(got["tripped"], got)
                self.assertIn(got["cycles"], (DEBOUNCE - 1, DEBOUNCE, DEBOUNCE + 1))
                self.assertEqual((got["state"], got["latch"], got["event_mask"]), ("hold", COLLISION, 0x02))
                self.assertTrue(got["held_measured"], "relaxed in place")
                self.assertFalse(got["traj_done"], "the path stopped")
            with self.subTest(build="('teleop',)", purpose=purpose):
                self.assertFalse(today["moving"][purpose]["tripped"], "PROGRAM is not compiled today")
                self.assertFalse(fitted["moving"][purpose]["tripped"], "nor by the fit alone")
                self.assertTrue(today["moving_added"][purpose]["tripped"], "unless CONFIG added it")
        for build, result in (("('teleop', 'program')", compiled), ("('teleop',)", today)):
            with self.subTest(build=build, mode="setpoint"):
                self.assertFalse(result["setpoint"]["tripped"], "SETPOINT never trips unless CONFIG adds it")
                self.assertTrue(result["setpoint_added"]["tripped"])
        self.assertNotEqual(compiled["arm_spec_hash"], today["arm_spec_hash"], "the board says which scope it has")


# A child interpreter on one tree's soft board (its own compiled core): the stop in MOVING for every purpose and in
# SETPOINT, with and without CONFIG key 1.
_SCOPE_CHILD = r"""
import json, os, sys
root = sys.argv[1]
for p in ("native/devboard", "native/protocol", "native/firmware/host"):
    sys.path.insert(0, os.path.join(root, *p.split("/")))
from edubotics_boardproto import _generated as G
from edubotics_boardproto import arm_spec_gen as spec
from edubotics_boardproto.reference import collision as ref
from edubotics_devboard import feetech_sim as fs
from edubotics_devboard.rig import HOME, Rig

COLLISION = 1 << G.BITS["latch"]["collision"]
PURPOSE = G.ENUMS["traj_purpose"]

def rig():
    r = Rig(fs.v1_arm(present=HOME), trace=False)
    r.cycles(2)
    r.session()
    assert r.do("ENERGISE") == "ok"
    return r

def outcome(r, since):
    states = r.states()[since:]
    rest = r.states()[since - 1]["load"][1]
    contact = next((s for s in states if abs(s["load"][1] - rest) > 300), None)
    trip = next((s for s in states if s["latch_mask"] & COLLISION), None)
    events = [e for e in r.events("collision")]
    out = {"tripped": trip is not None, "state": r.state, "latch": r.latch,
           "event_mask": events[0]["joint_mask"] if events else None,
           "traj_done": bool(r.events("traj_done")), "cycles": None, "held_measured": None}
    if trip is not None:
        out["cycles"] = trip["cycle"] - contact["cycle"] + 1
        out["held_measured"] = list(trip["goal"]) == ref.hold_goals(trip["pos"], trip["goal"], 0x3F, 0)
    return out

def moving(purpose, scope):
    r = rig()
    if scope:
        assert r.do("CONFIG", key=1, reserved=0, value=scope) == "ok"
    assert r.do("TRAJ", flags=0, purpose=PURPOSE[purpose], start_at_us=0,
                points=[{"t_us": 0, "tick": list(HOME)}, {"t_us": 4_000_000, "tick": list(HOME)}]) == "ok"
    r.run_us(600_000)
    since = len(r.states())
    r.bus.set_external_load(2, 400.0)
    r.run_us(600_000)
    result = outcome(r, since)
    r.close()
    return result

def streamed(mode, scope):
    r = rig()
    if scope:
        assert r.do("CONFIG", key=1, reserved=0, value=scope) == "ok"
    assert r.do("MODE", mode=mode, reserved=0) == "ok"
    end = r.now + 600_000
    while r.now < end:
        r.setpoint(HOME)
        r.run_us(33_333)
    since = len(r.states())
    r.bus.set_external_load(2, 400.0)
    end = r.now + 1_000_000
    while r.now < end:
        r.setpoint(HOME)
        r.run_us(33_333)
    result = outcome(r, since)
    r.close()
    return result

purposes = sys.argv[2].split(",")
print(json.dumps({
    "moving": {p: moving(p, 0) for p in purposes},
    "moving_added": {p: moving(p, 2) for p in purposes},
    "teleop": streamed(1, 0), "setpoint": streamed(2, 0), "setpoint_added": streamed(2, 1),
    "arm_spec_hash": spec.ARM_SPEC_HASH.hex()}))
"""


def _scope_child(root):
    done = subprocess.run([sys.executable, "-c", _SCOPE_CHILD, root, ",".join(PURPOSES)], capture_output=True,
                          text=True, timeout=1800)
    if done.returncode != 0:
        raise AssertionError(f"the scope child failed on {root}:\n{done.stdout[-3000:]}{done.stderr[-3000:]}")
    return json.loads(done.stdout.strip().splitlines()[-1])


FIT = ("COLLISION_FIT_RECORD = None", 'COLLISION_FIT_RECORD = "B6-20270115-1"')          # the line the fit's sign-off turns
# With it comes the rest of the block: numbers that were measured, a hair beside the design's. The renderer takes no record beside a design value.
MEASURED = {"COLLISION_A": (340.0, 204.2, 204.2, 340.3, 340.0), "HANG_TICKS_PER_LOAD": (0.0, -0.06807, -0.08208, -0.16416, 0.0)}


def _scratch_tree(case, *changes, driver=None):
    """A scratch checkout of native/ and the reference files with ``arm_spec.py`` changed ((old, new) each) (and,
    given ``driver`` = (old, new), the driver node's too: the arm spec equals the driver), rendered once (render.py,
    the arm spec's ARM_SPEC hash and every vector included)."""
    root = tempfile.mkdtemp(prefix="b16-scope-")
    case.addCleanup(shutil.rmtree, root, ignore_errors=True)
    ignore = shutil.ignore_patterns("__pycache__", "build", "*.pyc")
    for sub in ("protocol", "firmware", "devboard"):
        shutil.copytree(os.path.join(_REPO, "native", sub), os.path.join(root, "native", sub), ignore=ignore)
    for rel in list(reference_paths.PATHS.values()) + [reference_paths.COLLISION_DETECTOR,
                                                       reference_paths.COLLISION_MONITOR]:
        dest = os.path.join(root, *rel.split("/"))
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        shutil.copy2(reference_paths.abspath(rel), dest)
    path = os.path.join(root, "native", "protocol", "arm_spec.py")
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    if FIT in changes:
        changes += tuple((f"{name} = {getattr(arm_spec, name)!r}", f"{name} = {values!r}") for name, values in MEASURED.items()
                         if not any(old.startswith(name) for old, _new in changes))
    for old, new in changes:
        case.assertEqual(text.count(old), 1, old)
        text = text.replace(old, new)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    if driver is not None:
        node = os.path.join(root, *reference_paths.DRIVER_NODE.split("/"))
        with open(node, encoding="utf-8") as fh:
            text = fh.read()
        case.assertEqual(text.count(driver[0]), 1, driver[0])
        with open(node, "w", encoding="utf-8") as fh:
            fh.write(text.replace(*driver))
    done = subprocess.run([sys.executable, os.path.join(root, "native", "protocol", "render.py")], cwd=root,
                          capture_output=True, text=True, timeout=600)
    case.assertEqual(done.returncode, 0, done.stderr[-3000:])
    return root


class Unfitted(CollisionCase):
    """Until a B6 record names the model the stop is armed only where CONFIG asks for it (coordinator's decision 2026-12-24): the design
    values expect twice the weight, and a sound arm at rest read as a push."""

    def energised(self, bus=None, defines=(), **kw):
        return super().energised(bus, defines=defines, fitted=False, **kw)

    def test_teleop_is_not_armed_whatever_config_names(self):
        for scope in (0, *SCOPE.values(), sum(SCOPE.values())):
            with self.subTest(scope=scope):
                r = self.held(1, scope)
                since = self.press(r, run_us=1_000_000)
                self.assertFalse(any(st["flags"] & ARMED for st in r.states()), "the board never says that it is armed")
                self.assertEqual((r.events("collision"), r.latch), ([], 0))
                self.assertIsNotNone(contact_cycles(self, r, since)[0], "it was pressed")

    def test_teleops_end_is_not_armed_either(self):
        r = self.held(1)
        self.assertEqual(r.do("MODE", mode=0, reserved=0), "ok")
        self.press(r, run_us=1_000_000)
        self.assertEqual((r.events("collision"), r.latch), ([], 0))

    def test_config_arms_what_it_names(self):
        """What B6's contact run and X11 ask for."""
        r = self.held(2, SCOPE["setpoint"])
        self.assertTrue(r.last_state()["flags"] & ARMED)
        self.assertIsNotNone(contact_cycles(self, r, self.press(r))[1])
        r = self.moving(SCOPE["program"])
        self.assertTrue(r.last_state()["flags"] & ARMED)
        self.assertIsNotNone(contact_cycles(self, r, self.press(r))[1])

    def test_a_kernel_that_takes_it_for_fitted_is_found(self):
        r = self.held(1, defines=("BP_MUTANT=194",))
        self.assertTrue(r.last_state()["flags"] & ARMED, "the mutant arms it: test_teleop_is_not_armed_whatever_config_names fails on it")


def held_at(state):
    """The six goals of a hold in this STATE's cycle, every joint torqued and heard."""
    return ref.hold_goals(state["pos"], state["goal"], 0x3F, 0, fitted=True)


class Relax(CollisionCase):
    def test_it_holds_twice(self):
        r = self.held(1)
        since = self.press(r, run_us=300_000)
        trip = first_state_with(r, since, lambda st: st["latch_mask"] & COLLISION)
        self.assertIsNotNone(trip)
        self.assertEqual(list(trip["goal"]), held_at(trip), "in the trip's cycle: the reading and its hang")
        self.assertNotEqual(list(trip["goal"]), list(trip["pos"]))
        self.assertEqual((trip["mode"], trip["kernel_state"]), (0, S.STATE["hold"]))
        t0 = trip["board_us"]
        off = r.sb.clock.now_us - r.now                     # the bus log's µs − the board's
        for k, step in ((1, 25), (2, -40), (3, 30)):        # the arm sags meanwhile (moved by hand here)
            r.run_until(t0 + k * RELAX_US - 15_000)
            r.bus.move_by(3, step)
        r.run_until(t0 + 3 * RELAX_US + 50_000)
        batches = {}
        for t, sid, g in r.goal_writes():
            if t - off >= t0:
                batches.setdefault(t - off, {})[sid] = g
        when = sorted(batches)
        self.assertEqual(len(when), 2, "the trip's cycle and +0.35 s, nothing at +0.70 s nor at +1.05 s")
        for k, t in enumerate(when):
            st = max((s for s in r.states() if s["board_us"] <= t), key=lambda s: s["board_us"])
            self.assertLess(abs(st["board_us"] - (t0 + k * RELAX_US)), 10_000, f"send {k + 1} in its cycle")
            self.assertEqual(batches[t], dict(enumerate(held_at(st), 1)), f"send {k + 1}: the reading of its cycle and its hang, every torqued joint, the claw too")
        self.assertEqual(r.latch, COLLISION, "still latched, still holding")
        self.assertEqual(r.state, "hold")

    def test_the_trip_holds_the_reading_not_the_command(self):
        # Servo 1 ignores its goal writes while TELEOP commands it 60 ticks on: its command and its reading part, and
        # the relax takes the reading.
        r = self.held(1)
        r.bus.ignore_writes(1, 42, count=10_000)
        q = list(HOME)
        q[0] += 60
        stream(r, q, 200_000)
        self.assertEqual(r.last_state()["goal"][0], q[0])
        since = self.press(r, run_us=300_000, q=q)
        trip = first_state_with(r, since, lambda st: st["latch_mask"] & COLLISION)
        self.assertEqual(trip["goal"][0], trip["pos"][0], "goal := measured (joint 1 carries nothing)")
        self.assertNotEqual(trip["goal"][0], q[0])

    def test_clear_latch_ends_the_recaptures_at_rest(self):
        r = self.held(1)
        since = self.press(r, run_us=300_000)
        trip = first_state_with(r, since, lambda st: st["latch_mask"] & COLLISION)
        r.bus.set_external_load(2, 0.0)
        r.run_until(trip["board_us"] + 100_000)
        self.assertEqual(r.do("CLEAR_LATCH", mask=COLLISION), "ok")
        mark = r.mark()
        r.run_until(trip["board_us"] + 1_000_000)
        self.assertEqual(r.goal_writes(mark), [], "no re-capture once the latch is cleared")
        self.assertEqual(r.state, "hold")

    def test_clear_latch_ends_the_recaptures(self):
        r = self.held(1)
        since = self.press(r, run_us=300_000)
        trip = first_state_with(r, since, lambda st: st["latch_mask"] & COLLISION)
        r.bus.set_external_load(2, 0.0)
        r.run_until(trip["board_us"] + 100_000)
        self.assertEqual(r.do("CLEAR_LATCH", mask=COLLISION), "ok")
        start = list(r.last_state()["goal"])
        target = list(start)
        target[0] += 60
        self.assertEqual(r.traj([(0, start), (1_500_000, target)]), "ok")
        r.run_until(trip["board_us"] + 1_000_000)
        off = r.sb.clock.now_us - r.now
        path = [g for t, sid, g in r.goal_writes() if sid == 1 and t - off > trip["board_us"] + 100_000]
        self.assertEqual(path, sorted(path), "no re-capture drags the path back to a reading")
        self.assertGreater(path[-1], start[0] + 30)
        self.assertEqual(r.state, "moving")

    def test_a_trip_in_moving_stops_the_path_in_place(self):
        r = self.moving(SCOPE["program"])
        since = self.press(r, run_us=400_000)
        trip = first_state_with(r, since, lambda st: st["latch_mask"] & COLLISION)
        self.assertIsNotNone(trip)
        self.assertEqual(trip["kernel_state"], S.STATE["hold"])
        self.assertEqual(list(trip["goal"]), held_at(trip))
        self.assertEqual(r.events("traj_done") + r.events("stop_done"), [], "the path was dropped, not finished")
        self.assertEqual(r.traj([(0, HOME), (1_000_000, HOME)]), "collision_latched")


class StopHoldMeasured(CollisionCase):
    """STOP „hold measured": the same hold, whoever asks for it."""

    def test_with_a_fitted_model_and_without(self):
        for fitted in (True, False):
            with self.subTest(fitted=fitted):
                r = self.energised(fs.v1_arm(present=HOME), fitted=fitted)
                before = r.last_state()
                self.assertEqual(r.do("STOP", kind=2, reserved=0), "ok")
                r.cycles(2)
                self.assertEqual(list(r.last_state()["goal"]), held_at(before) if fitted else list(before["pos"]))
                self.assertEqual(r.state, "hold")


class PathEnd(CollisionCase):
    """A path's end stays judged until the arm is at rest (owner decision 2026-12-14; TELEOP's too, coordinator
    2026-12-14): after every scope that judges motion (TELEOP; SETPOINT and PROGRAM once added) the stop keeps
    judging HOLD until every torqued arm joint has stayed within the gate for COLLISION_TAIL_REST_S, at most
    COLLISION_TAIL_MAX_S after the last cycle judged there."""

    SPAN_US = 1_500_000

    def path(self, scope=SCOPE["program"], q_end=HOME, span_us=SPAN_US, defines=()):
        """A rig MOVING from HOME to ``q_end`` along a two-point TRAJ; the board time its last point is due."""
        r = self.energised(fs.v1_arm(present=HOME), defines=defines)
        if scope:
            self.assertEqual(r.do("CONFIG", key=1, reserved=0, value=scope), "ok")
        self.assertEqual(r.traj([(0, HOME), (span_us, q_end)]), "ok")
        return r, r.now + span_us

    @staticmethod
    def last_moving(r):
        return max(i for i, st in enumerate(r.states()) if st["kernel_state"] in (S.STATE["moving"],
                                                                                  S.STATE["stopping"]))

    def press_before_end(self, before_us, scope=SCOPE["program"], defines=()):
        """(the rig, the STATE index of the path's last MOVING cycle, the index the press shows first)."""
        r, end = self.path(scope, defines=defines)
        r.run_until(end - before_us)
        since = len(r.states())
        r.bus.set_external_load(2, CONTACT)
        r.run_us(1_000_000)
        return r, self.last_moving(r), since

    def armed_after_end(self, r):
        """(the path's last MOVING STATE, the last armed STATE after it or None)."""
        states = r.states()
        end = self.last_moving(r)
        armed = [st for st in states[end + 1:] if st["flags"] & ARMED]
        return states[end], (armed[-1] if armed else None)

    def test_a_press_just_before_a_paths_end_trips(self):
        for before in (100_000, 0):
            with self.subTest(press_before_end_ms=before // 1000):
                r, end, since = self.press_before_end(before)
                contact, trip = contact_cycles(self, r, since)
                self.assertIsNotNone(trip, "judged after the path's last point")
                self.assertGreater(trip["cycle"], r.states()[end]["cycle"], "the trip comes in the tail")
                self.assertIn(trip["cycle"] - contact["cycle"] + 1, (DEBOUNCE - 1, DEBOUNCE, DEBOUNCE + 1))
                self.assertEqual((trip["kernel_state"], r.events("collision")[0]["joint_mask"]),
                                 (S.STATE["hold"], 0x02))
                self.assertTrue(r.events("traj_done"), "the path had ended")
        with self.subTest(scope="program not added"):
            r, _end, _since = self.press_before_end(0, scope=0)
            self.assertEqual((r.latch, r.events("collision")), (0, []), "no PROGRAM, no tail")

    def test_a_paths_end_without_contact_is_judged_until_the_arm_rests(self):
        # A stationary path rests from its end on: judged exactly the rest time. The slowest stop the simulator shows
        # (joint 2 over 2.2 rad commanded at the goal-speed cap, at rest 610 ms after the end): judged until it has
        # rested the rest time, well inside the hard maximum. Neither trips.
        fast = list(HOME)
        fast[1] += round(2.2 / spec.RAD_PER_TICK)
        for label, q_end, span_us in (("stationary", HOME, self.SPAN_US),
                                      ("joint 2 at the cap", fast, round(2.2 / 4.36 * 1e6))):
            with self.subTest(path=label):
                r, end = self.path(q_end=q_end, span_us=span_us)
                r.run_until(end + 2_000_000)
                self.assertEqual((r.latch, r.events("collision")), (0, []))
                last, armed = self.armed_after_end(r)
                states = r.states()
                fast = max((i for i in range(len(states)) if any(abs(states[i]["vel"][j]) > ref.GATE_STEPS
                                                                   for j in range(5))), default=0)
                # the first cycle of the tail at rest for good: the path's first HOLD STATE was still judged in
                # MOVING (the state changes after the stop has judged its cycle), the tail starts after it
                rest = states[max(fast, self.last_moving(r) + 1) + 1]
                self.assertIsNotNone(armed)
                self.assertEqual(armed["board_us"] - rest["board_us"] + 10_000, TAIL_REST_US,
                                 "judged until the arm has rested the rest time, not a cycle longer")
                self.assertLess(armed["board_us"] - last["board_us"], TAIL_MAX_US)

    def test_the_tail_ends_at_its_hard_maximum(self):
        # Joint 5 loses every other reply after the path's end: a joint with no speed reading is not at rest, so the
        # arm never rests and the tail ends at its maximum after the path's last point (no BUS_FAULT: never 1 s on end).
        r, end = self.path()
        r.run_until(end)
        while r.now < end + TAIL_MAX_US + 400_000:
            r.bus.drop_replies(5, count=2, addr=56)
            r.cycles(2)
        last, armed = self.armed_after_end(r)
        self.assertEqual(r.latch, 0)
        self.assertLessEqual(armed["board_us"] - last["board_us"], TAIL_MAX_US)
        self.assertGreater(armed["board_us"] - last["board_us"], TAIL_MAX_US - 20_000, "and not before it")

    def press_before_mode_ends(self, mode, scope, before_us, defines=()):
        """TELEOP (1) or SETPOINT (2) streaming HOME, a press ``before_us`` before MODE HOLD ends the mode; (the rig,
        the STATE index the press shows first, the board time the mode ended)."""
        r = self.held(mode, scope, defines=defines)
        since = len(r.states())
        r.bus.set_external_load(2, CONTACT)
        stream(r, HOME, before_us)
        self.assertEqual(r.do("MODE", mode=0, reserved=0), "ok")
        ended = r.now
        r.run_us(1_000_000)
        return r, since, ended

    def test_a_press_just_before_a_mode_ends_trips(self):
        # TELEOP and SETPOINT (its bit added) have the same tail as PROGRAM (coordinator's decision 2026-12-14: the
        # servos lag their last goal, so the end of the stream is not the end of the motion).
        for mode, scope in ((1, 0), (2, SCOPE["setpoint"])):
            for before in (100_000, 0):
                with self.subTest(mode="teleop" if mode == 1 else "setpoint", press_before_end_ms=before // 1000):
                    r, since, ended = self.press_before_mode_ends(mode, scope, before)
                    contact, trip = contact_cycles(self, r, since)
                    self.assertIsNotNone(trip, "judged after the mode's end")
                    self.assertGreaterEqual(trip["board_us"], ended, "the trip comes in the tail")
                    self.assertIn(trip["cycle"] - contact["cycle"] + 1, (DEBOUNCE - 1, DEBOUNCE, DEBOUNCE + 1))
                    self.assertEqual(r.events("collision")[0]["joint_mask"], 0x02)

    def test_a_mode_end_without_contact_is_judged_until_the_arm_rests(self):
        for mode, scope in ((1, 0), (2, SCOPE["setpoint"])):
            with self.subTest(mode="teleop" if mode == 1 else "setpoint"):
                r = self.held(mode, scope)
                self.assertEqual(r.do("MODE", mode=0, reserved=0), "ok")
                ended = r.now
                r.run_us(2_000_000)
                self.assertEqual((r.latch, r.events("collision")), (0, []))
                armed = [st for st in r.states() if st["board_us"] > ended and st["flags"] & ARMED]
                self.assertTrue(armed, "the tail")
                self.assertGreaterEqual(armed[-1]["board_us"] - ended, TAIL_REST_US - 20_000, "judged the rest time")
                self.assertLessEqual(armed[-1]["board_us"] - ended, TAIL_REST_US + 20_000, "and no longer")

    def test_a_latch_that_ends_teleop_is_followed_by_collision(self):
        # The tail judges after TELEOP ended for any reason, a latch included: a contact that persists trips there and
        # COLLISION joins the first latch (safe: the trip's measured hold releases what the commanded hold keeps
        # pushing into). Spec C's C5-03 must expect `collision` after teleop LOST with that latch and clear both.
        for cause in ("stop_key", "teleop_lost"):
            with self.subTest(cause=cause):
                r = self.latch_then_contact(cause)
                self.assertEqual(r.latch, LATCH[cause] | COLLISION)
                first, trip = r.events(cause)[0], r.events("collision")[0]
                self.assertLessEqual(first["board_us"], trip["board_us"], "collision comes after the first latch")
                tripped = first_state_with(r, 0, lambda st: st["latch_mask"] & COLLISION)
                self.assertEqual(list(tripped["goal"]), held_at(tripped), "relaxed in place")
                self.assertEqual(r.do("CLEAR_LATCH", mask=LATCH[cause] | COLLISION), "ok")
                self.assertEqual(r.latch, 0, "one CLEAR_LATCH of both keys")
        with self.subTest(mutant=191):
            r = self.latch_then_contact("stop_key", defines=("BP_MUTANT=191",))
            self.assertEqual(r.latch, LATCH["stop_key"], "without TELEOP's tail no second latch")

    def energise_in_the_tail(self, defines=()):
        """A stationary path's tail, ENERGISE 50 ms after its end: (armed before it, armed in any cycle after it)."""
        r, end = self.path(defines=defines)
        r.run_until(end + 50_000)
        before = bool(r.last_state()["flags"] & ARMED)
        self.assertEqual(r.do("ENERGISE"), "ok")
        energised = r.now
        r.run_us(400_000)
        return before, any(st["flags"] & ARMED for st in r.states() if st["board_us"] > energised)

    def test_energise_settles_the_tail(self):
        # The settle window after ENERGISE, unobservable before the tail (every arming needed a mode entry, which
        # settles too): an ENERGISE in a tail disarms the stop for its window. Mutant 189 does not settle there.
        self.assertEqual(self.energise_in_the_tail(), (True, False))
        with self.subTest(mutant=189):
            self.assertEqual(self.energise_in_the_tail(defines=("BP_MUTANT=189",)), (True, True))

    def test_each_tail_mutant_fails(self):
        # Kernel mutants (host builds only): 185 no tail, 186 the tail ends at the first cycle at rest, 187 no hard
        # maximum, 191 no tail after TELEOP. Each changes what one of the tests above observes.
        for mutant in (185, 186):
            with self.subTest(mutant=mutant):
                r, _end, _since = self.press_before_end(0, defines=(f"BP_MUTANT={mutant}",))
                self.assertEqual(r.latch & COLLISION, 0, "the press at the path's end goes unjudged")
        with self.subTest(mutant=187):
            r, end = self.path(defines=("BP_MUTANT=187",))
            r.run_until(end)
            while r.now < end + TAIL_MAX_US + 400_000:
                r.bus.drop_replies(5, count=2, addr=56)
                r.cycles(2)
            last, armed = self.armed_after_end(r)
            self.assertGreater(armed["board_us"] - last["board_us"], TAIL_MAX_US + 300_000, "judged on and on")
        with self.subTest(mutant=191):
            r, _since, _ended = self.press_before_mode_ends(1, 0, 0, defines=("BP_MUTANT=191",))
            self.assertEqual(r.latch & COLLISION, 0, "the press at TELEOP's end goes unjudged")


class Teleop(CollisionCase):
    def test_trip_sets_hold_and_no_teleop_lost(self):
        for mode, scope in ((1, 0), (2, SCOPE["setpoint"])):
            with self.subTest(mode=mode):
                r = self.held(mode, scope)
                q = list(HOME)
                since = self.press(r, run_us=300_000)
                trip = first_state_with(r, since, lambda st: st["latch_mask"] & COLLISION)
                self.assertIsNotNone(trip)
                self.assertEqual(trip["latch_mask"], COLLISION, "no TELEOP_LOST / SETPOINT_LOST on top")
                self.assertEqual(trip["mode"], 0, "mode HOLD in the trip's cycle")
                # the source kept streaming after the trip: those setpoints were refused `latched` (one event a
                # second, §3.4), and one more changes no goal either
                refused = [e for e in r.events("setpoint_refused") if e["board_us"] > trip["board_us"]]
                self.assertEqual(len(refused), 1)
                self.assertEqual((refused[0]["data"][0], refused[0]["data"][2]), (5, S.CODES["latched"]))
                goal = list(r.last_state()["goal"])
                q[0] += 50
                mark = r.mark()
                r.setpoint(q)
                r.cycles(2)
                self.assertTrue(all(g == goal[sid - 1] for _t, sid, g in r.goal_writes(mark)))
                self.assertEqual(r.do("MODE", mode=mode, reserved=0), "collision_latched")
                self.assertEqual(r.do("TRAJ", flags=0, purpose=0, start_at_us=0,
                                      points=[{"t_us": 0, "tick": list(HOME)}]), "collision_latched")
                self.assertEqual(r.do("ENERGISE"), "ok", "ENERGISE stays allowed")
                self.assertEqual(r.latch, COLLISION, "and does not clear the latch")
                self.assertEqual(r.do("CLEAR_LATCH", mask=COLLISION), "ok")
                self.assertEqual(r.latch, 0)


class ACollisionIsAStop(CollisionCase):
    """The board counts its stops, and an order names those its asker knew of (B11, ``test_native_kernel_stops.py``). A trip is one:
    whoever asked for power, for a motion or for the clear before it had not seen it. The number moves once for a trip, not
    again for the second hold at +0.35 s nor for the setpoints that still come."""

    def tripped(self, mode=1, scope=0):
        """(rig, the number before the press) 0.7 s after it: tripped, held twice, the source still streaming."""
        r = self.held(mode, scope)
        knew = r.last_state()["stops"]
        since = self.press(r, run_us=700_000)
        trip = first_state_with(r, since, lambda st: st["latch_mask"] & COLLISION)
        self.assertIsNotNone(trip)
        self.assertEqual(trip["stops"], knew + 1, "the latch and its number stand in one STATE")
        return r, knew

    def test_a_trip_counts_once(self):
        for mode, scope in ((1, 0), (2, SCOPE["setpoint"])):
            with self.subTest(mode=mode):
                r, knew = self.tripped(mode, scope)
                self.assertEqual({st["stops"] for st in r.states() if st["latch_mask"] & COLLISION}, {knew + 1})
                self.assertEqual(len(r.events("collision")), 1)

    def test_an_order_from_before_it_does_nothing(self):
        r, knew = self.tripped()
        mark = r.mark()
        for order, (name, fields) in ORDERS.items():
            with self.subTest(order=order):
                self.assertEqual(r.do(name, stops=knew, **fields), "stopped_since")
        r.run_us(300_000)
        self.assertEqual((r.writes(mark), r.latch, r.state), ([], COLLISION, "hold"), "no servo was written, no latch cleared")
        # whoever has seen the trip is told of it, and gets on once he has cleared it
        path = ORDERS["a path"][1]
        self.assertEqual(r.do("TRAJ", **path), "collision_latched")
        r.bus.set_external_load(2, 0.0)
        self.assertEqual(r.do("CLEAR_LATCH", mask=COLLISION), "ok")
        self.assertEqual(r.do("TRAJ", **path), "ok")

    def test_a_trip_in_the_very_cycle_of_the_order(self):
        """The order waits in the board's queue while the count reaches its last cycle: the stop judges first (§5.2)."""
        for order, (name, fields) in ORDERS.items():
            with self.subTest(order=order):
                r = self.held(1)
                knew, since, rest = r.view()["stops"], len(r.states()), r.states()[-1]["load"][1]
                r.bus.set_external_load(2, CONTACT)
                while sum(1 for st in r.states()[since:] if abs(st["load"][1] - rest) > 300) < DEBOUNCE - 1:
                    r.setpoint(HOME)
                    r.cycles(1)
                self.assertEqual((r.latch, r.view()["stops"]), (0, knew), "not yet")
                self.assertEqual(r.do(name, stops=knew, **fields), "stopped_since")
                self.assertEqual(r.latch, COLLISION)

    def test_the_clear_of_the_stop_before_it_leaves_it(self):
        """TELEOP ends by the STOP key, and the arm still presses: the trip in the tail is a second stop, which the clear of the
        first knows nothing of."""
        r = self.latch_then_contact("stop_key")
        first = first_state_with(r, 0, lambda st: st["latch_mask"])
        self.assertEqual((first["latch_mask"], r.last_state()["stops"]), (LATCH["stop_key"], first["stops"] + 1))
        self.assertEqual(r.do("CLEAR_LATCH", mask=LATCH["stop_key"] | COLLISION, stops=first["stops"]), "stopped_since")
        self.assertEqual(r.latch, LATCH["stop_key"] | COLLISION)

    def test_an_arm_it_cannot_judge_does_not_go_on(self):
        """Without one servo's place there is no gravity model, and the stop judges no load of joints 2 to 4. The motion ends by
        itself, once its goal has left the silent servo ``SILENT_GOAL_TICKS`` behind, and no servo is written another goal."""
        r = self.held(2, SCOPE["setpoint"])
        knew, q = r.last_state()["stops"], list(HOME)
        r.bus.set_silent(4, True)
        r.bus.set_external_load(2, CONTACT)
        while r.state == "setpoint" and q[3] < HOME[3] + 3 * spec.SILENT_GOAL_TICKS:
            q[3] += 5
            stream(r, q, 10_000)
        self.assertEqual((r.state, r.latch, r.last_state()["stops"]), ("hold", LATCH["bus_fault"], knew + 1))
        self.assertLessEqual(q[3] - HOME[3], spec.SILENT_GOAL_TICKS + 10)
        mark = r.mark()
        r.run_us(1_000_000)
        self.assertEqual((r.events("collision"), r.goal_writes(mark)), ([], []))


class Names(unittest.TestCase):
    def test_latch_and_event_names_match_spec_c(self):
        from edubotics_armlink import teleop  # noqa: PLC0415
        from edubotics_boardproto import _generated as G  # noqa: PLC0415
        from edubotics_boardproto import codes, texts_de  # noqa: PLC0415

        self.assertEqual(G.BITS["latch"]["collision"], 0)
        self.assertEqual(codes.BY_NAME["collision"].value, 110)
        self.assertEqual(codes.BY_NAME["collision_latched"].value, 7)
        names = set(G.BITS["latch"]) | {c.name for c in codes.CODES}
        self.assertFalse({n for n in names if "collision_hold" in n.lower()}, "rev 3's COLLISION_HOLD is gone (FX-C12)")
        self.assertIn(("collision", "collision"), teleop.LATCH_CODES)
        self.assertIn("Gelenk 2, 3", texts_de.sentence("collision", joints="2, 3"))
        self.assertTrue(texts_de.sentence("collision_latched"))


if __name__ == "__main__":
    unittest.main()
