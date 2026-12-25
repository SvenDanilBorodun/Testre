# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A trial value in the servos: what it is, and the note on the disk that it is there (spec B, B17: X1 and X2).

Two gates run once more with a servo register at another value than the arm ships with. No guard of the board or of the
product reads these two registers, so the only thing that knows of them is this note: ``trial_registers.py`` writes it, with
every old value, BEFORE the first write, and closes it only when the servos have read the old values again after a power
cycle. Until then every program that touches the servos refuses to start (``check``, through ``bench_bus.require_bench``),
except the one that says which trial it is for.
"""

from __future__ import annotations

import json
import os

from . import record

SCHEMA = "edubotics-bench-trial/1"
DIR = "_trial"                   # beside the records; the closed notes stay there as the evidence
OPEN = "open.json"
P_COEFFICIENT, MAXIMUM_ACCELERATION = 21, 85
# {name: (register, trial value, what for)}
TRIALS = {
    "p16": (P_COEFFICIENT, 16, "X2 once more at the position gain LeRobot gives its SO arms"),
    "acc85": (MAXIMUM_ACCELERATION, 254, "X1's image 254 once more with the servo's own upper limit raised"),
}


class TrialOpen(SystemExit):
    """The servos carry a trial value the program was not told about, or do not carry the one it asks for."""


def folder(records_dir=None):
    return os.path.join(record.phase_dir(records_dir), DIR)


def note(records_dir=None):
    """The open trial's note, or None. A note nobody can read is an open trial all the same: ``ValueError``."""
    try:
        with open(os.path.join(folder(records_dir), OPEN), encoding="utf-8") as fh:
            found = json.load(fh)
    except FileNotFoundError:
        return None
    if not isinstance(found, dict) or found.get("schema") != SCHEMA or found.get("trial") not in TRIALS:
        raise ValueError("not a trial's note")
    return found


def write(doc, name=OPEN, records_dir=None):
    """The note, on the disk before this returns."""
    where = folder(records_dir)
    os.makedirs(where, exist_ok=True)
    path = os.path.join(where, name)
    with open(path + ".new", "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=2, sort_keys=True)
        fh.write("\n")
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(path + ".new", path)
    return path


def close(doc, name, records_dir=None):
    """The note becomes evidence under ``name``."""
    path = write(doc, name, records_dir)
    os.remove(os.path.join(folder(records_dir), OPEN))
    return path


def closed(records_dir=None):
    """The notes of every trial that was closed."""
    where, out = folder(records_dir), []
    for name in sorted(os.listdir(where)) if os.path.isdir(where) else ():
        if name.endswith(".json") and name != OPEN:
            with open(os.path.join(where, name), encoding="utf-8") as fh:
                out.append(json.load(fh))
    return out


def counts(doc, records_dir=None):
    """Does a run's record count? One without a trial does. One with a trial does when the servos really carried the value: the first
    ``restore`` after it still found it in all six (a power cycle in between would have taken it), or none has looked yet."""
    name = doc["parameters"].get("trial")
    if name is None:
        return True
    value = TRIALS[name][1]
    try:
        now = note(records_dir)
    except ValueError:
        now = None
    return any(n["trial"] == name and n["opened_at"] <= doc["started_at"] <= n.get("restore_began_at", doc["started_at"]) and
               set(n.get("found_at_restore", {"": value}).values()) == {value} for n in [*closed(records_dir), *([now] if now else [])])


RESTORE = "python native/bench/trial_registers.py restore --bench --port <the HAT's servo socket>"


def still_open(records_dir=None):
    """What a program that he breaks off says of an open trial; "" without one."""
    try:
        found = note(records_dir)
    except (OSError, ValueError):
        return f"\nThe note of a register trial cannot be read: the servos may carry a trial value. First: {RESTORE}"
    return "" if found is None else (f"\nThe trial „{found['trial']}“ is still open: its value is in the servos only while the 12 V is on. To put the old one back: "
                                     f"{RESTORE}")


def check(wanted=None, records_dir=None):
    """Refuses to start unless the servos carry exactly the trial ``wanted`` (None: no trial at all)."""
    try:
        found = note(records_dir)
    except (OSError, ValueError) as exc:
        raise TrialOpen(f"The note of a register trial cannot be read ({exc}): the servos may carry a trial value. Run\n"
                        f"  {RESTORE}\nbefore anything else.") from exc
    name = None if found is None else found["trial"]
    if name == wanted and not (found and "restore_began_at" in found):
        return found
    if name is None:
        raise TrialOpen(f"--trial {wanted}: the servos do not carry it. First: python native/bench/trial_registers.py set {wanted} …")
    register, value, _why = TRIALS[name]
    if "restore_began_at" in found:
        raise TrialOpen(f"The old values are being put back ({name}, since {found['restore_began_at']}), and that did not come to its end. Finish it "
                        f"first (SW1 in the set-up position, the arm limp and lying):\n  {RESTORE}")
    raise TrialOpen(f"The servos may still carry a trial value: register {register} = {value} ({name}, since {found['opened_at']}). "
                    f"Put them back first (SW1 in the set-up position, the arm limp and lying):\n  {RESTORE}")


def add_argument(parser):
    parser.add_argument("--trial", choices=sorted(TRIALS), default=None,
                        help="the trial value the servos carry now (trial_registers.py set …)")
