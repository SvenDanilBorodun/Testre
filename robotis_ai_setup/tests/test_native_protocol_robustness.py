# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""10⁶ seeded random and mutated streams through both decoders (spec B, B01 acceptance 5).

``robust_streams.py`` (Python) and ``bp_host robust`` (C, built with ASan and UBSan) draw the
same streams from the same generator. Each folds every frame verdict, message verdict and
decoded value into a CRC-32 digest: equal digests mean the two decoders agreed on every frame
of every stream. Neither may raise anything but its own reject path, and every accepted frame
and message must re-encode to the bytes it arrived as.
"""

from __future__ import annotations

import os
import re
import sys
import unittest

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_HOST = os.path.join(_REPO, "native", "firmware", "host")
sys.path.insert(0, _HOST)

import hostbuild  # noqa: E402
import robust_streams  # noqa: E402

SEED = 0xB01
STREAMS = 1_000_000


class StreamRobustness(unittest.TestCase):
    def test_python_and_sanitised_c_agree_on_a_million_streams(self):
        if hostbuild.compiler() is None:
            reason = "no C compiler (cc) on PATH: the C decoder is not checked here"
            if os.environ.get("GITHUB_ACTIONS"):
                self.fail(reason)
            print(f"\nSKIP: {reason}", file=sys.stderr)
            self.skipTest(reason)
        result = hostbuild.run(hostbuild.build(), "robust", hostbuild.VECTORS, hex(SEED), str(STREAMS))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stderr, "", "a sanitizer or the runner reported something")
        c = dict(re.findall(r"(\w+)=(\S+)", result.stdout))

        py = robust_streams.run(hostbuild.VECTORS, SEED, STREAMS)
        self.assertEqual(py["violations"], 0)
        self.assertEqual(int(c["violations"]), 0)
        self.assertEqual(int(c["streams"]), STREAMS)
        for key in ("frames", "msgs_ok", "overflows"):
            self.assertEqual(int(c[key]), py[key], key)
        self.assertEqual(c["digest"], py["digest"])
        # The streams reach every drop rule and every message verdict, not only the CRC check.
        self.assertTrue(all(n > 0 for n in py["frame_rejects"]), py["frame_rejects"])
        self.assertTrue(all(n > 0 for n in py["msg_rejects"]), py["msg_rejects"])
        self.assertGreater(py["msgs_ok"], 100_000)


if __name__ == "__main__":
    unittest.main()
