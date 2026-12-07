# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What the board protocol has frozen, milestone by milestone (spec B, B01 acceptance 9; FX-A4).

At B01: the framing and PROBE, PROBE_ACK, HELLO, HELLO_ACK, HEARTBEAT, ERROR and ACK — the
layouts discovery, the session handshake and the update-only session need, which never change.
After the P7 bench (B10): DFU_* and REBOOT (``FROZEN-DFU.json``). At B18: every layout of
protocol 1 (``FROZEN-1.json``). There is no "v0".
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
import unittest

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_PROTOCOL = os.path.join(_REPO, "native", "protocol")
sys.path.insert(0, _PROTOCOL)

import render  # noqa: E402

FROZEN_BOOTSTRAP = os.path.join(_PROTOCOL, "FROZEN-BOOTSTRAP.json")
FROZEN_DFU = os.path.join(_PROTOCOL, "FROZEN-DFU.json")
FROZEN_1 = os.path.join(_PROTOCOL, "FROZEN-1.json")

# The file's own hash: changing the frozen file needs this line changed too, in plain sight.
FROZEN_BOOTSTRAP_SHA256 = "9246d444f8f959c79df749511bee19dacf47d42315704791a10593f7d35faf39"
BOOTSTRAP = ("PROBE", "PROBE_ACK", "HELLO", "HELLO_ACK", "HEARTBEAT", "ERROR", "ACK")


class FrozenAtB01(unittest.TestCase):
    def test_bootstrap_layouts_and_framing(self):
        with open(FROZEN_BOOTSTRAP, "rb") as fh:
            raw = fh.read()
        self.assertEqual(hashlib.sha256(raw).hexdigest(), FROZEN_BOOTSTRAP_SHA256,
                         "FROZEN-BOOTSTRAP.json changed: the bootstrap layouts never change; "
                         "a layout break needs a new protocol version beside it")
        frozen = json.loads(raw)
        rendered = render.bootstrap_layout()
        self.assertEqual(rendered, frozen,
                         "a bootstrap layout or the framing differs from FROZEN-BOOTSTRAP.json; "
                         "add a new protocol version instead of changing a frozen layout")
        self.assertEqual(sorted(m["name"] for m in frozen["messages"]), sorted(BOOTSTRAP))
        self.assertEqual(frozen["golden_probe_wire"], "0003010101020409454442507da4dff200")
        hello_ack = next(m for m in frozen["messages"] if m["name"] == "HELLO_ACK")
        names = [f["name"] for f in hello_ack["fields"]]
        self.assertEqual(names[-3:], ["boot_id", "schema_hash", "features"])   # FX-A6, FX-A8, revision 7
        self.assertEqual(frozen["enums"]["host_kind"]["update_only"], 4)       # FX-A2

    def test_the_schema_marks_exactly_these_as_frozen_at_b01(self):
        data = render.load()
        self.assertEqual(sorted(m["name"] for m in data["messages"] if m["frozen"] == "B01"), sorted(BOOTSTRAP))
        self.assertEqual(sorted(m["name"] for m in data["messages"] if m["frozen"] == "P7"),
                         sorted(["DFU_BEGIN", "DFU_DATA", "DFU_END", "DFU_CONFIRM", "REBOOT"]))


@unittest.skipUnless(os.path.exists(FROZEN_DFU), "frozen after the P7 bench: B10 writes FROZEN-DFU.json")
class FrozenAfterP7(unittest.TestCase):
    def test_dfu_layouts_unchanged(self):
        with open(FROZEN_DFU, encoding="utf-8") as fh:
            frozen = json.load(fh)
        data = render.load()
        rendered = [render.message_layout(m) for m in data["messages"] if m["frozen"] == "P7"]
        self.assertEqual(rendered, frozen["messages"])


@unittest.skipUnless(os.path.exists(FROZEN_1), "frozen at the seam freeze: B18 writes FROZEN-1.json")
class FrozenAtB18(unittest.TestCase):
    def test_v1_layouts_unchanged(self):
        with open(FROZEN_1, encoding="utf-8") as fh:
            frozen = json.load(fh)
        data = render.load()
        self.assertEqual([render.message_layout(m) for m in data["messages"]], frozen["messages"])


if __name__ == "__main__":
    unittest.main()
