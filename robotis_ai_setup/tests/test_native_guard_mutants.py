# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The guard vectors have teeth: each listed mutant of the firmware core fails at least one vector
(spec B, B07a acceptance 2 and B07 acceptance 2; appendix protocol §6.4 mutants 1–10, 12 and 13).

A mutant is compiled with ``-DBP_MUTANT=<n>`` (host builds only: the core refuses to compile a
mutant without ``-DBP_HOST_BUILD``). The unmutated core, built with the same machinery
(``BP_MUTANT=0``), passes every vector, so a failure is the mutant's and nothing else's.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest

_TESTS = os.path.dirname(os.path.abspath(__file__))
if _TESTS not in sys.path:
    sys.path.insert(0, _TESTS)

from test_native_guard_vectors import VARIANTS, hostbuild, run_family  # noqa: E402

_CORE = os.path.join(os.path.dirname(_TESTS), "..", "native", "firmware", "core")


class Mutants(unittest.TestCase):
    def _run(self, family, mutant, variant=None):
        defines = [f"BP_MUTANT={mutant}"] + ([f"BP_VARIANT={variant}"] if variant is not None else [])
        return run_family(self, family, defines=tuple(defines))

    def test_the_unmutated_core_passes_every_family(self):
        for family in ("reg40_span", "probe", "status_bits", "fbus", "edge", "edge_gate", "wrong_way", "clamp", "seed",
                       "band"):
            for name, variant in VARIANTS.items():
                with self.subTest(family=family, variant=name):
                    out = self._run(family, 0, variant)
                    self.assertEqual(out["mismatches"], 0, out["stderr"][:2000])

    def test_mutant_7_span_index_le_len_is_caught(self):
        # `index <= len` reads the byte just past the payload: a forbidden value there must refuse
        # a write the driver allows.
        out = self._run("reg40_span", 7)
        self.assertGreaterEqual(out["mismatches"], 1)

    def test_mutant_8_allowlist_accepts_2_in_one_variant_is_caught(self):
        # The dropped damping value 2 reappearing in the bench build only: the reg40 family runs in
        # every variant, so a variant-dependent allowlist cannot pass.
        caught = {name: self._run("reg40_span", 8, variant)["mismatches"] for name, variant in VARIANTS.items()}
        self.assertGreaterEqual(caught["bench"], 1, caught)
        self.assertGreaterEqual(sum(caught.values()), 1)

    def test_mutant_9_fingerprint_window_tolerance_2_is_caught(self):
        out = self._run("probe", 9)
        self.assertGreaterEqual(out["mismatches"], 1)

    # ── B07: the torque-on guards ──
    def test_ge_instead_of_gt_is_caught(self):
        # Mutant 1, wrong way `naive >= th`: the 1/16-grid vectors of §12 P8 passed it with 0 mismatches;
        # the full error domain catches it (P9), at |error| = threshold for every threshold above 2048.
        out = self._run("wrong_way", 1)
        self.assertGreaterEqual(out["mismatches"], 1)

    def test_mutant_2_wrapped_le_naive_is_caught(self):
        out = self._run("wrong_way", 2)
        self.assertGreaterEqual(out["mismatches"], 1)

    def test_mutant_3_edge_le_margin_is_caught(self):
        out = self._run("edge", 3)
        self.assertGreaterEqual(out["mismatches"], 1)

    def test_mutant_4_edge_without_the_transition_gate_is_caught(self):
        out = self._run("edge_gate", 4)
        self.assertGreaterEqual(out["mismatches"], 1)

    def test_mutant_5_clamp_4096_minus_m_is_caught(self):
        out = self._run("clamp", 5)
        self.assertGreaterEqual(out["mismatches"], 1)

    def test_mutant_6_clamp_lower_bound_m_minus_1_is_caught(self):
        out = self._run("clamp", 6)
        self.assertGreaterEqual(out["mismatches"], 1)

    def test_mutant_10_band_lt_for_le_is_caught(self):
        out = self._run("band", 10)
        self.assertGreaterEqual(out["mismatches"], 1)

    def test_mutant_12_seed_clamped_by_the_command_clamp_is_caught(self):
        out = self._run("seed", 12)
        self.assertGreaterEqual(out["mismatches"], 1)

    def test_mutant_13_edge_domain_stops_at_the_register_is_caught(self):
        # An out-of-register present (−1, 4096, …) passing the edge rule.
        out = self._run("edge", 13)
        self.assertGreaterEqual(out["mismatches"], 1)

    def test_the_boot_probe_runs_the_same_band_and_edge_rules(self):
        # One implementation of each rule: the boot fingerprint judges the band and the edge through
        # boot_band_ok and edge_parked, so their mutants fail the probe family too.
        for mutant in (3, 10, 13):
            with self.subTest(mutant=mutant):
                self.assertGreaterEqual(self._run("probe", mutant)["mismatches"], 1)

    def test_a_mutant_cannot_reach_a_firmware_build(self):
        # Without BP_HOST_BUILD a mutant does not compile (the #error guard in both core files).
        hostbuild.need_compiler(self)
        cc = hostbuild.compiler()
        with tempfile.TemporaryDirectory() as tmp:
            for source in ("fbus.c", "guards.c"):
                with self.subTest(source=source):
                    result = subprocess.run(
                        [cc, "-std=c11", "-c", "-DBP_MUTANT=7", "-I", _CORE, os.path.join(_CORE, source),
                         "-o", os.path.join(tmp, "x.o")], capture_output=True, text=True)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn("BP_MUTANT is for the host mutant tests only", result.stderr)


if __name__ == "__main__":
    unittest.main()
