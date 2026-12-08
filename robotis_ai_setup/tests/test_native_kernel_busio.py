# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The SYNC_READ the kernel calls equals today's driver (spec B, B08; review finding FW-10).

The ``fbus`` guard family proves ``fbus.c::bp_fbus_parse_sync_read`` equal to the driver's ``sync_read``.
This file proves the function the kernel really calls, ``busio.c::bp_bus_sync_read`` (the bus reads, then
that one parser over the bytes received), on the same rows and on a seeded differential of random and
mutated reply streams: an id the board asked for reads OK with the driver's status byte and data exactly
when the driver's ``sync_read`` returns it.
"""

from __future__ import annotations

import json
import os
import random
import sys
import tempfile
import unittest

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
for _p in (os.path.join(_REPO, "native", "protocol"), os.path.join(_REPO, "native", "protocol", "vectors"),
           os.path.join(_REPO, "native", "firmware", "host")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import gen_guard_vectors as ggv  # noqa: E402
import hostbuild  # noqa: E402

FBUS = os.path.join(_REPO, "native", "protocol", "vectors", "guards", "fbus.json")
STREAMS = 20_000


def driver_rows(seed, count):
    """OP_SYNC_PARSE rows of random and mutated reply streams with the driver's ``sync_read`` verdict."""
    rng = random.Random(seed)
    rows = []

    def reply(sid, n):
        return ggv._packet(sid, rng.choice((0, 0, 0x20)), [rng.randrange(256) for _ in range(n)])

    for _ in range(count):
        length = rng.choice((1, 2, 6, 6, 6, 9, 15))
        ids = list(range(1, rng.randint(2, 7)))
        stream = b""
        for sid in ids:
            kind = rng.random()
            if kind < 0.55:
                stream += reply(sid, length)
            elif kind < 0.62:
                stream += reply(rng.choice(ids + [9]), length)            # another id, a repeated one
            elif kind < 0.70:
                stream += reply(sid, rng.randint(0, 16))                  # another length
            elif kind < 0.78:
                stream += reply(sid, length)[:rng.randint(0, 5 + length)]  # cut short
            elif kind < 0.86:
                good = bytearray(reply(sid, length))
                good[rng.randrange(2, len(good))] ^= 1 << rng.randrange(8)   # a flipped bit
                stream += bytes(good)
            elif kind < 0.93:
                stream += bytes(rng.randrange(256) for _ in range(rng.randint(1, 4)))  # noise first
                stream += reply(sid, length)
            else:
                pass                                                       # silent
        bus, capture = ggv._bus(stream)
        capture.written = b""
        result = bus.sync_read(56, length, ids)
        out = [capture.pos, len(result)]
        for sid, (error, data) in result.items():
            out += [sid, error, len(data)] + list(data)
        rows.append([ggv.OP_SYNC_PARSE, length, len(ids), len(stream)] + list(stream) + out)
    return rows


class LiveSyncRead(unittest.TestCase):
    def setUp(self):
        if hostbuild.compiler() is None:
            self.skipTest("no C compiler")

    def run_live(self, path):
        binary = hostbuild.build_kernel_vectors()
        return hostbuild.run(binary, "sync_read_live", path)

    def test_the_fbus_rows(self):
        out = self.run_live(FBUS)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertRegex(out.stdout, r"family=sync_read_live cases=(\d+) mismatches=0")
        self.assertIn("skipped=1 ", out.stdout, "only the 0-byte read the board never asks")

    def test_a_seeded_differential_against_the_driver(self):
        rows = driver_rows(0x5EAD10, STREAMS)
        doc = {"ops": {"sync_parse": ggv.OP_SYNC_PARSE}, "cases": rows}
        fd, path = tempfile.mkstemp(suffix=".json")
        os.close(fd)
        try:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write('{\n"ops": ' + json.dumps(doc["ops"]) + ',\n"cases": [\n')
                fh.write(",\n".join(json.dumps(r, separators=(",", ":")) for r in rows))
                fh.write("\n]\n}\n")
            out = self.run_live(path)
        finally:
            os.unlink(path)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr[:3000])
        self.assertIn(f"family=sync_read_live cases={STREAMS} mismatches=0", out.stdout)


if __name__ == "__main__":
    unittest.main()
