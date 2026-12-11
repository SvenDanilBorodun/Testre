# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""``render.py`` renders the kernel vectors in ONE pass after an ``arm_spec.py`` change (FW-8, B08).

Each case copies the protocol and firmware trees (and the driver files ``reference_paths`` names) into
a scratch checkout, changes one value of ``arm_spec.py``, runs ``render.py`` once and then requires
``render.py --check`` to pass AND every kernel vector file to equal a full recompute (``fast=False``:
every fuzz hash computed again, nothing reused). The second case is gate X3's planned re-derivation of
a joint's speed limit, which must not crash the render: the research's 48 representative frames keep
their verdicts only as a cross-check pinned to the research's own table. The firmware's sanitised vector
runner, built from the regenerated headers of the same pass, then replays the kernel families.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_PROTOCOL = os.path.join(_REPO, "native", "protocol")
sys.path.insert(0, _PROTOCOL)
sys.path.insert(0, os.path.join(_REPO, "native", "firmware", "host"))

import hostbuild  # noqa: E402
import reference_paths  # noqa: E402

_FULL_RECOMPUTE = r"""
import os, sys
sys.path.insert(0, os.path.join(sys.argv[1], "native", "protocol", "vectors"))
import gen_kernel_vectors as g
bad = []
for rel, text in g.render_all(fast=False).items():
    with open(os.path.join(sys.argv[1], rel), encoding="utf-8", newline="") as fh:
        if fh.read() != text:
            bad.append(rel)
print("stale:", " ".join(bad) if bad else "none")
sys.exit(1 if bad else 0)
"""

# The firmware's own runner, built from the scratch tree's regenerated headers, replays the new vectors.
_C_RUNNER = r"""
import json, os, sys
root = sys.argv[1]
sys.path.insert(0, os.path.join(root, "native", "firmware", "host"))
import hostbuild
binary = hostbuild.build_kernel_vectors()
for family in ("stop", "read_fail", "setpoint_validate", "generator"):
    path = os.path.join(root, "native", "protocol", "vectors", "executor", family + ".json")
    with open(path, encoding="utf-8") as fh:
        doc = json.load(fh)
    out = hostbuild.run(binary, family, path)
    want = "family=%s cases=%d mismatches=0 hash=%s" % (family, doc["count"], doc["hash"])
    if out.returncode != 0 or want not in out.stdout:
        print(family, out.returncode, out.stdout[-2000:], out.stderr[-2000:])
        sys.exit(1)
print("C runner: every family equal")
"""


class OnePassRender(unittest.TestCase):
    def _tree(self, old, new):
        root = tempfile.mkdtemp(prefix="render-one-pass-")
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        ignore = shutil.ignore_patterns("__pycache__", "build", "*.pyc")
        shutil.copytree(os.path.join(_REPO, "native", "protocol"), os.path.join(root, "native", "protocol"),
                        ignore=ignore)
        shutil.copytree(os.path.join(_REPO, "native", "firmware"), os.path.join(root, "native", "firmware"),
                        ignore=ignore)
        for rel in reference_paths.PATHS.values():
            dest = os.path.join(root, *rel.split("/"))
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            shutil.copy2(reference_paths.abspath(rel), dest)
        spec = os.path.join(root, "native", "protocol", "arm_spec.py")
        with open(spec, encoding="utf-8") as fh:
            text = fh.read()
        self.assertEqual(text.count(old), 1, old)
        with open(spec, "w", encoding="utf-8") as fh:
            fh.write(text.replace(old, new))
        return root

    def _run(self, root, *args):
        return subprocess.run([sys.executable, os.path.join(root, "native", "protocol", "render.py"), *args],
                              cwd=root, capture_output=True, text=True, timeout=600)

    def _one_pass(self, old, new):
        hostbuild.need_compiler(self, "the regenerated vectors' C runner")
        root = self._tree(old, new)
        first = self._run(root)
        self.assertEqual(first.returncode, 0, first.stderr[-3000:])
        self.assertNotIn("run render.py once more", first.stderr)
        check = self._run(root, "--check")
        self.assertEqual(check.returncode, 0, "one render.py must leave nothing stale:\n" + check.stderr[-3000:])
        full = subprocess.run([sys.executable, "-c", _FULL_RECOMPUTE, root], capture_output=True, text=True,
                              timeout=600)
        self.assertEqual(full.returncode, 0, full.stdout + full.stderr[-3000:])
        runner = subprocess.run([sys.executable, "-c", _C_RUNNER, root], capture_output=True, text=True,
                                timeout=900)
        self.assertEqual(runner.returncode, 0, runner.stdout[-3000:] + runner.stderr[-3000:])
        return root

    def test_a_stop_cap_change_renders_in_one_pass(self):
        self._one_pass("T_STOP_CAP_US = 2_000_000", "T_STOP_CAP_US = 1_500_000")

    def test_a_speed_limit_re_derivation_renders(self):
        # gate X3: the speed limits are re-derived from the first V1 recordings
        self._one_pass("SETPOINT_V_TICKS_S = (1698, 2260, 1673, 1105, 1028, 2840)",
                       "SETPOINT_V_TICKS_S = (1600, 2260, 1673, 1105, 1028, 2840)")


class ResearchCrossCheck(unittest.TestCase):
    def test_the_research_verdicts_hold_under_todays_table(self):
        """Today's table IS the research's: every one of the 48 frames keeps its research verdict."""
        sys.path.insert(0, os.path.join(_PROTOCOL, "vectors"))
        import gen_kernel_vectors as g  # noqa: PLC0415

        self.assertTrue(g.research_table_holds(), "the arm spec moved away from the research's table")
        self.assertEqual(g.research_mismatches(), [])
        self.assertEqual(len(g.RESEARCH_48), 48)


if __name__ == "__main__":
    unittest.main()
