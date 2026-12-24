# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What is already recorded: the records of this arm and this image, and which of a program's cases they hold (spec B, B17).

A record counts for the arm its rig names and for the image that ran (``parameters.image``, and its hash where both sides know
one). A case is done when its newest record holds it without a failure; one that failed or was not done is asked again.
"""

from __future__ import annotations

import json
import os

from . import record, trial


def load(records_dir=None):
    """Every whole record that counts, the oldest first. A folder that is none (a refused one, a run still open, a trial's note)
    begins with ``_`` or ``.``; a damaged one is left out and named by ``damaged``; a trial's run whose value was gone does not
    count (``trial.counts``)."""
    root = record.phase_dir(records_dir)
    out = []
    for name in sorted(os.listdir(root)) if os.path.isdir(root) else ():
        if name[0] in "_." or not os.path.isdir(os.path.join(root, name)):
            continue
        try:
            with open(os.path.join(root, name, "record.json"), encoding="utf-8") as fh:
                doc = json.load(fh)
        except (OSError, ValueError):
            continue
        if not record.record_problems(doc) and trial.counts(doc, records_dir):
            doc["folder"] = os.path.join(root, name)
            out.append(doc)
    return sorted(out, key=lambda d: (d["started_at"], int(d["record_id"].rsplit("-", 1)[1])))


def damaged(records_dir=None):
    root = record.phase_dir(records_dir)
    return [name for name in (sorted(os.listdir(root)) if os.path.isdir(root) else ())
            if name[0] not in "_." and os.path.isdir(os.path.join(root, name))
            and record.verify_record_folder(os.path.join(root, name))]


def same_image(doc, image, sha256=""):
    known = (doc["firmware"] or {}).get("sha256", "")
    return doc["parameters"].get("image") == image and not (known and sha256 and known != sha256)


def of(docs, gate, arm_serial, image=None, sha256="", **parameters):
    """The records of ``gate`` of this arm (and image, and with these parameters)."""
    return [d for d in docs if d["gate"] == gate and d["rig"]["arm_serial"] == arm_serial
            and (image is None or same_image(d, image, sha256))
            and all(d["parameters"].get(k) == v for k, v in parameters.items())]


def newest(docs, gate, arm_serial, image=None, **parameters):
    found = of(docs, gate, arm_serial, image, **parameters)
    return found[-1] if found else None


def holds(docs, arm_serial, pose=None, payload_g=None):
    """RG-H1's holds (a run of the falls alone is none), of one ``pose``: its name, or a typed pose's five joints."""
    out = []
    for doc in of(docs, "RG-H1", arm_serial):
        about = doc["parameters"]
        if about["part"] == "fall" or payload_g not in (None, about["payload_g"]) or pose not in (None, about["pose"]["name"], about["pose"]["arm_rad"]):
            continue
        out.append(doc)
    return out


def cases(docs):
    """{case: (its numbers with their ``failures``, the record's id)}, the newest of each, over ``docs`` (oldest first)."""
    out = {}
    for doc in docs:
        for case, numbers in doc["summary"].get("cases", {}).items():
            if case not in doc["summary"].get("not_run", {}):
                out[case] = (numbers, doc["record_id"])
    return out


def left(docs, every_case):
    """The cases no record holds without a failure."""
    done = {case for case, (numbers, _id) in cases(docs).items() if not numbers.get("failures")}
    return [c for c in every_case if c not in done]
