# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The arm spec's generated files are current and say what ``arm_spec.py`` says (spec B, B07a).

``bp_arm_spec.h`` (the firmware) and ``edubotics_boardproto/arm_spec_gen.py`` (the app) are
rendered by ``render.py``; byte equality with the rendering proves currency, and a small C program
compiled against the header (and an import of the Python file) proves the rendered values are
the arm spec's, not merely the renderer's.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_PROTOCOL = os.path.join(_REPO, "native", "protocol")
_CORE = os.path.join(_REPO, "native", "firmware", "core")
_TESTS = os.path.dirname(os.path.abspath(__file__))
for _p in (_PROTOCOL, _TESTS):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import arm_spec  # noqa: E402
import render  # noqa: E402
from edubotics_boardproto import arm_spec_gen  # noqa: E402
from test_native_guard_vectors import hostbuild  # noqa: E402

PRINT_HEADER = r"""
#include <stdio.h>
#include <stdint.h>
#include "generated/bp_arm_spec.h"
#define ROW(name, init, n) do { static const long v[] = init; size_t k; printf("%s", name); \
    for (k = 0; k < (n); k++) { printf(" %ld", v[k]); } printf("\n"); } while (0)
int main(void) {
    ROW("ids", BP_ARM_SERVO_IDS_INIT, BP_ARM_N_SERVOS);
    ROW("signs", BP_ARM_JOINT_SIGNS_INIT, BP_ARM_N_SERVOS);
    ROW("lo", BP_ARM_WINDOW_LO_INIT, BP_ARM_N_SERVOS);
    ROW("hi", BP_ARM_WINDOW_HI_INIT, BP_ARM_N_SERVOS);
    ROW("max_torque", BP_FP_MAX_TORQUE_INIT, BP_ARM_N_SERVOS);
    ROW("models", BP_STS_ACCEPTED_MODELS_INIT, BP_STS_N_ACCEPTED_MODELS);
    ROW("leader_ids", BP_LEADER_SERVO_IDS_INIT, BP_LEADER_N_SERVOS);
    ROW("leader_lo", BP_LEADER_WINDOW_LO_INIT, BP_LEADER_N_SERVOS);
    ROW("leader_hi", BP_LEADER_WINDOW_HI_INIT, BP_LEADER_N_SERVOS);
    ROW("reg40", BP_SAFE_TORQUE_ENABLE_INIT, BP_SAFE_TORQUE_ENABLE_N);
    ROW("status_bits", BP_STATUS_BITS_INIT, BP_STATUS_BITS_N);
    ROW("slot_reg", BP_FP_SLOT_REG_INIT, BP_FP_SLOTS);
    ROW("slot_size", BP_FP_SLOT_SIZE_INIT, BP_FP_SLOTS);
    ROW("pass_reg40", BP_PASSTHROUGH_REG40_INIT, BP_PASSTHROUGH_REG40_N);
    printf("scalars %ld %ld %ld %ld %ld %ld %ld %ld %ld %ld %ld %ld %ld %ld %ld %ld %ld %ld %ld\n",
           (long)BP_TICKS_PER_REV, (long)BP_CENTER_TICK, (long)BP_LOOP_HZ, (long)BP_WRITE_ACCELERATION,
           (long)BP_GOAL_SPEED_CAP_STEPS, (long)BP_SEED_SPEED_STEPS, (long)BP_BOOT_POSITION_TOLERANCE_TICKS,
           (long)BP_EDGE_REFUSE_MARGIN_TICKS, (long)BP_TORQUE_ABORT_ERROR_TICKS, (long)BP_GOAL_EDGE_MARGIN_TICKS,
           (long)BP_GOAL_EDGE_MARGIN_MAX_TICKS, (long)BP_POST_ENERGISE_READ_ATTEMPTS, (long)BP_READ_FAIL_STOP_US,
           (long)BP_BOOT_TORQUE_ON_ATTEMPTS, (long)BP_BOOT_TORQUE_ON_RETRY_US, (long)BP_PROTECTION_CURRENT,
           (long)BP_OVERLOAD_TORQUE, (long)BP_RESPONSE_STATUS_LEVEL, (long)BP_LEADER_MAX_TORQUE);
    printf("pass_mask %lu %lu\n", (unsigned long)BP_PASSTHROUGH_WRITE_MASK_LO, (unsigned long)BP_PASSTHROUGH_WRITE_MASK_HI);
    printf("fp %ld %ld %ld %ld %ld\n", (long)BP_FP_WINDOW_TOLERANCE_TICKS, (long)BP_PHASE_MULTITURN_BIT,
           (long)BP_FP_CHECK_RETURN_DELAY, (long)BP_FP_CHECK_PHASE_BYTE, (long)BP_REG_TORQUE_ENABLE);
    return 0;
}
"""


class ArmSpecFilesAreCurrent(unittest.TestCase):
    def test_every_rendered_file_equals_the_checked_in_file(self):
        rendered = render.render_arm_spec_all()
        self.assertEqual(sorted(rendered), sorted([render.OUT_ARM_SPEC_H, render.OUT_ARM_SPEC_PY]))
        for rel, text in rendered.items():
            with self.subTest(file=rel):
                with open(os.path.join(_REPO, rel), "rb") as fh:
                    self.assertEqual(fh.read(), text.encode("utf-8"), f"{rel} is stale: run render.py")
                self.assertIn("GENERATED — do not edit", text[:2000])
                self.assertIn("from native/protocol/arm_spec.py", text[:2000])

    def test_render_check_sees_a_stale_header(self):
        generated = render.generated_files()
        self.assertEqual(render.drift(generated=generated), [])
        stale = dict(generated)
        stale[render.OUT_ARM_SPEC_H] = generated[render.OUT_ARM_SPEC_H].replace(
            "#define BP_EDGE_REFUSE_MARGIN_TICKS 40", "#define BP_EDGE_REFUSE_MARGIN_TICKS 39")
        self.assertNotEqual(stale[render.OUT_ARM_SPEC_H], generated[render.OUT_ARM_SPEC_H])
        self.assertEqual(render.drift(generated=stale), [render.OUT_ARM_SPEC_H])


class TheAppCopyIsTheArmSpec(unittest.TestCase):
    def test_every_constant_is_carried_with_its_value_and_type(self):
        constants = render.arm_spec_constants(arm_spec)
        self.assertIn("WINDOWS", constants)
        self.assertIn("LEADER_MAX_TORQUE", constants)
        for name, value in constants.items():
            with self.subTest(name=name):
                self.assertEqual(getattr(arm_spec_gen, name), value)
                self.assertEqual(type(getattr(arm_spec_gen, name)), type(value))
        public = {n for n in vars(arm_spec_gen) if n.isupper()}
        self.assertEqual(public, set(constants) | {"ARM_SPEC_HASH"})  # the hash of the rest (D6)
        self.assertEqual(arm_spec_gen.ARM_SPEC_HASH, render.arm_spec_hash(arm_spec))


class TheFirmwareHeaderIsTheArmSpec(unittest.TestCase):
    def test_the_compiled_header_values(self):
        hostbuild.need_compiler(self)
        with tempfile.TemporaryDirectory() as tmp:
            src, binary = os.path.join(tmp, "p.c"), os.path.join(tmp, "p")
            with open(src, "w", encoding="utf-8") as fh:
                fh.write(PRINT_HEADER)
            build = subprocess.run([hostbuild.compiler(), *hostbuild.CFLAGS, "-I", _CORE, src, "-o", binary],
                                   capture_output=True, text=True)
            self.assertEqual(build.returncode, 0, build.stderr)
            out = hostbuild.run(binary)
        self.assertEqual(out.returncode, 0, out.stderr)
        rows = {line.split()[0]: [int(x) for x in line.split()[1:]] for line in out.stdout.splitlines()}
        a = arm_spec
        self.assertEqual(rows["ids"], list(a.SERVO_IDS))
        self.assertEqual(rows["signs"], list(a.JOINT_SIGNS))
        self.assertEqual(rows["lo"], [w[0] for w in a.WINDOWS])
        self.assertEqual(rows["hi"], [w[1] for w in a.WINDOWS])
        self.assertEqual(rows["max_torque"], list(a.MAX_TORQUE_EXPECTED))
        self.assertEqual(rows["models"], list(a.STS_ACCEPTED_MODELS))
        self.assertEqual(rows["leader_ids"], list(a.LEADER_SERVO_IDS))
        self.assertEqual(rows["leader_lo"], [w[0] for w in a.LEADER_WINDOWS])
        self.assertEqual(rows["leader_hi"], [w[1] for w in a.LEADER_WINDOWS])
        self.assertEqual(rows["reg40"], list(a.SAFE_TORQUE_ENABLE_VALUES))
        self.assertEqual(rows["status_bits"], [m for m, _ in a.STATUS_BITS])
        self.assertEqual(rows["slot_reg"], [r for _s, r, _z in a.FINGERPRINT_SLOTS])
        self.assertEqual(rows["slot_size"], [z for _s, _r, z in a.FINGERPRINT_SLOTS])
        self.assertEqual(rows["pass_reg40"], list(a.PASSTHROUGH_REG40_VALUES))
        self.assertEqual(rows["scalars"], [
            a.TICKS_PER_REV, a.CENTER_TICK, a.LOOP_HZ, a.WRITE_ACCELERATION, a.GOAL_SPEED_CAP_STEPS,
            a.SEED_SPEED_STEPS, a.BOOT_POSITION_TOLERANCE_TICKS, a.EDGE_REFUSE_MARGIN_TICKS,
            a.TORQUE_ABORT_ERROR_TICKS, a.GOAL_EDGE_MARGIN_TICKS, a.GOAL_EDGE_MARGIN_MAX_TICKS,
            a.POST_ENERGISE_READ_ATTEMPTS, round(a.READ_FAIL_STOP_S * 1e6), a.BOOT_TORQUE_ON_ATTEMPTS,
            round(a.BOOT_TORQUE_ON_RETRY_S * 1e6), a.PROTECTION_CURRENT, a.OVERLOAD_TORQUE,
            a.RESPONSE_STATUS_LEVEL, a.LEADER_MAX_TORQUE])
        mask = rows["pass_mask"][0] | (rows["pass_mask"][1] << 32)
        self.assertEqual({r for r in range(64) if mask >> r & 1}, set(a.PASSTHROUGH_WRITE_REGISTERS))
        self.assertEqual(rows["fp"], [a.FP_WINDOW_TOLERANCE_TICKS, a.PHASE_MULTITURN_BIT,
                                      int(a.RETURN_DELAY_CHECKED), int(bool(a.PHASE_EXPECTED)),
                                      a.STS_REGISTERS["TORQUE_ENABLE"][0]])


class TheRendererRefusesWhatTheFirmwareDoesNotImplement(unittest.TestCase):
    def _spec(self, **changes):
        module = render.load_arm_spec()
        for name, value in changes.items():
            setattr(module, name, value)
        return module

    def test_register_40_other_than_0_and_1(self):
        with self.assertRaises(ValueError):
            render.render_arm_spec_all(self._spec(SAFE_TORQUE_ENABLE_VALUES=(0, 1, 2)))

    def test_a_phase_byte_table_before_its_firmware_code(self):
        with self.assertRaises(ValueError):
            render.render_arm_spec_all(self._spec(PHASE_EXPECTED={777: 0, 2825: 0}))

    def test_a_window_outside_the_register(self):
        with self.assertRaises(ValueError):
            render.render_arm_spec_all(self._spec(WINDOWS=((0, 4096),) * 6))


if __name__ == "__main__":
    unittest.main()
