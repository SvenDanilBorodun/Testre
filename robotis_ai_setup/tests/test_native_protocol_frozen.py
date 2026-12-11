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
FROZEN_BOOTSTRAP_SHA256 = "3068b41f7d213bb9ecab9227ddb328a608f35d26b8c3ca6fe992ac0eaecc2f47"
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

    def test_the_codes_the_bootstrap_carries_are_frozen_too(self):
        """FW-7: an update-only host two versions old reads these numbers in HELLO_ACK, ERROR and ACK;
        a renumbering must fail here, not pass render.py --check after a re-render."""
        with open(FROZEN_BOOTSTRAP, encoding="utf-8") as fh:
            frozen = json.load(fh)
        self.assertEqual(frozen["codes"]["refusal"], {
            "session": 20, "bad_length": 22, "unknown_type": 23, "not_in_variant": 29, "app_too_old": 31,
            "firmware_too_old": 32, "update_only_session": 38})
        self.assertEqual(frozen["codes"]["result_ok"], 0)
        probe = frozen["codes"]["probe"]
        self.assertEqual((probe["ok"], probe["read_failed"], probe["edge_at_boot"], probe["all_silent"]),
                         (200, 203, 208, 215))
        self.assertEqual(sorted(probe.values()), sorted(set(range(200, 219)) - {214}))  # 214 retired, 219 unused
        self.assertEqual(frozen["enums"]["kernel_state"]["provision_fault"], 2)
        self.assertEqual(frozen["enums"]["kernel_state"]["update"], 11)
        data = render.load()
        codes = {c["name"]: c["value"] for c in data["codes"]}
        for kind, table in frozen["codes"].items():
            if isinstance(table, dict):
                for name, value in table.items():
                    self.assertEqual(codes[name], value, f"{kind} code {name!r} renumbered")
        self.assertEqual(data["enums"]["kernel_state"], frozen["enums"]["kernel_state"])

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
