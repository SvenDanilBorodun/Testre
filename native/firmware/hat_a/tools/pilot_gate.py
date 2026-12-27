# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What must hold before the release key signs a firmware for a school, whatever image it is (spec B, B10; D-B18).

``fwsign.py`` asks ``problems()`` after it has checked the image itself against its BUILD-MANIFEST.json, and refuses with
exit code 3 while anything is left. Stdlib only; it reads the checkout it lies in and never sees a key.

**A new condition is one line in PILOT_CONDITIONS**: a name and a function that takes the repository's root and returns what is
wrong, ``[]`` when it holds. A condition that cannot be read is not met: an exception refuses too. How a value that must
name a signed-off record asks it: ``signed_off`` and ``test_native_hat_a_signing.py::PilotGate``.
"""

from __future__ import annotations

import glob
import importlib.util
import json
import os
import re

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", ".."))


def _module(root, *path):
    where = os.path.join(root, *path)
    spec = importlib.util.spec_from_file_location("bp_gate_" + os.path.splitext(path[-1])[0], where)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def signoffs(root, gate="*"):
    """[(file name, the owner's sign-off)] of a gate; one that does not satisfy its schema raises."""
    record = _module(root, "native", "bench", "lib", "record.py")
    schema = record.load_schema(os.path.join(root, "native", "bench", "schema", "signoff-1.json"))
    out = []
    for path in sorted(glob.glob(os.path.join(root, "native", "bench", "signoffs", f"{gate}-[0-9]*.json"))):
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
        wrong = record.validate(doc, schema)
        if wrong or (gate != "*" and doc["gate"] != gate):
            raise ValueError(f"{os.path.basename(path)} is no sign-off of {gate}: {'; '.join(wrong) or doc['gate']}")
        out.append((os.path.basename(path), doc))
    return out


def signed_off(root, record_id):
    """The owner accepted this bench record (``approved``, or ``changed``: with other bars)."""
    return isinstance(record_id, str) and any(record_id in doc["record_ids"] and doc["decision"] != "rejected"
                                              for _name, doc in signoffs(root))


def owner_fw_ci(root):
    """The owner was asked whether CI builds the firmware; any answer will do (D-B18: asked, not presumed)."""
    return [] if signoffs(root, "OWNER-FW-CI") else [
        "no native/bench/signoffs/OWNER-FW-CI-<n>.json: the owner's answer to „add a `native-firmware` job to `ci.yml` "
        "before the first pilot firmware?“"]


def nothing_unmeasured(root):
    left = _module(root, "native", "bench", "unmeasured.py").entries(
        os.path.join(root, "native", "bench", "unmeasured.json"))
    return [f"{len(left)} values still wait for a bench (native/bench/unmeasured.json), the first is {left[0]['constant']}"] if left else []


def accepted(gate, also=lambda root, records: []):
    """The owner's last word on a gate names bench records that are there, whole and of this gate, and it is not no. ``also``: what else must be
    true of them."""
    def condition(root):
        found = sorted(signoffs(root, gate), key=lambda item: int(item[0].rsplit("-", 1)[1].split(".")[0]))
        if not found or found[-1][1]["decision"] == "rejected" or not found[-1][1]["record_ids"]:
            return [f"no native/bench/signoffs/{gate}-<n>.json in which the owner accepts its bench records"]
        record, records, wrong = _module(root, "native", "bench", "lib", "record.py"), [], []
        for name in found[-1][1]["record_ids"]:
            folder = os.path.join(root, "native", "bench", "records", "phase1", name)
            damaged = record.verify_record_folder(folder)
            wrong += [f"{name}, which {found[-1][0]} names: {text}" for text in damaged]
            if not damaged:
                records.append(record.read_record(folder))
                if records[-1]["gate"] != gate:
                    wrong.append(f"{name} is a record of {records[-1]['gate']}, not of {gate}")
        return wrong or also(root, records)
    return condition


def this_update(root, records):
    """The power cuts met the update this checkout has. The image to be signed is this checkout's, file for file (``fwsign.committed_state``)."""
    now = _module(root, "native", "firmware", "hat_a", "tools", "update_ground.py").fingerprint(os.path.join(root, "native", "firmware"))
    return [f"{doc['record_id']} was measured on another update than this firmware has: sitting 6 is due again (native/bench/sitting.py)"
            for doc in records if doc["parameters"].get("update_ground") != now]


def protocol_frozen(root):
    """What a school's board speaks is spoken for ever: the version, and the messages that update it."""
    with open(os.path.join(root, "native", "firmware", "core", "generated", "bp_msgs.h"), encoding="utf-8") as fh:
        frozen = re.search(r"^#define BP_PROTOCOL_FROZEN 1$", fh.read(), re.M)
    left = [] if frozen else ["the protocol's version is not frozen (B18)"]
    if not os.path.isfile(os.path.join(root, "native", "protocol", "FROZEN-DFU.json")):
        left.append("the update's messages are not frozen: no native/protocol/FROZEN-DFU.json (after P7)")
    return left


PILOT_CONDITIONS = (
    ("OWNER-FW-CI", owner_fw_ci),
    ("unmeasured values", nothing_unmeasured),
    ("P7", accepted("P7", this_update)),
    ("HIL", accepted("HIL")),
    ("the protocol", protocol_frozen),
)


def problems(root=ROOT, conditions=PILOT_CONDITIONS):
    out = []
    for name, condition in conditions:
        try:
            out += [f"{name}: {text}" for text in condition(root)]
        except Exception as exc:  # noqa: BLE001 - what cannot be asked is not met
            out.append(f"{name}: {type(exc).__name__}: {exc}")
    return out
