# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What is already recorded: the records of this arm and this image, and which of a program's cases they hold (spec B, B17).

A record counts for the arm its rig names, as long as neither the arm was changed after it (``changes``) nor another build of the firmware ran
on that arm since (``builds``): then it is ``older``, for the sitting, for the programs that read each other's records and for the values
alike. A case is done when its newest record holds it without a failure; one that failed or was not done is asked again.
"""

from __future__ import annotations

import os

from . import record, trial


def load(records_dir=None):
    """Every record that counts, the oldest first. A folder that is none (a refused one, a run still open, a trial's note)
    begins with ``_`` or ``.``; a damaged one, its raw files too, is left out and named by ``damaged``; a trial's run whose value was
    gone does not count (``trial.counts``). ``older``: why a record says nothing of the arm as it is now (``marked``), or None."""
    root = record.phase_dir(records_dir)
    out = []
    for name in sorted(os.listdir(root)) if os.path.isdir(root) else ():
        if name[0] in "_." or not os.path.isdir(os.path.join(root, name)):
            continue
        doc = record.read_record(os.path.join(root, name))
        if doc is not None and not record.verify_record_folder(os.path.join(root, name)) and trial.counts(doc, records_dir):
            doc["folder"] = os.path.join(root, name)
            out.append(doc)
    return marked(sorted(out, key=_when))


def _when(doc):
    return doc["started_at"], int(doc["record_id"].rsplit("-", 1)[1])


# ── what the arm was before its last change ─────────────────────────────────
CHANGED = "CHANGED"
THE_ARM = "the arm, whatever runs on the board"          # ``parameters.true_of`` of a record that no other build of the firmware makes older
# In a register dump: what changes by itself, or by what a program writes, and is no setting.
LIVE = ("present_voltage", "acceleration", "torque_limit", "lock", "unread_registers")


def changes(docs):
    """{arm serial: [(when, what)]}: what the operator reported (``sitting.py changed``), and every register dump of the arm whose
    settings are not those of the dump before it (another servo, or provisioned again)."""
    out, before = {}, {}
    for doc in docs:
        arm = doc["rig"]["arm_serial"]
        if doc["gate"] == CHANGED:
            out.setdefault(arm, []).append((_when(doc), doc["summary"]["what"]))
            before.pop(arm, None)
        elif doc["gate"] == "B9" and doc["parameters"].get("servos") == "arm":
            now = {(sid, name): value for sid, servo in doc["summary"]["servos"].items() for name, value in servo.items()
                   if name not in LIVE and value is not None}
            was = before.get(arm, now)
            other = sorted({f"servo {sid} {name}" for sid, name in now.keys() & was.keys() if now[sid, name] != was[sid, name]})
            if other:
                out.setdefault(arm, []).append((_when(doc), f"its registers are other ones ({', '.join(other[:3])}{', …' if len(other) > 3 else ''})"))
            before[arm] = {**was, **now}
    return out


def _build(doc):
    """(the image, the commit the board named, the hash of the file that was flashed)."""
    return doc["parameters"].get("image"), doc["parameters"].get("git_sha", ""), (doc["firmware"] or {}).get("sha256", "")


def builds(docs):
    """{arm serial: (the commit of the build that ran on it last, {image: the hash of its file})}. ``images.sh`` builds every image from one
    commit, so one commit is „now" for all of them: a repaired ``prod`` makes what a ``bench`` image of the build before measured older too."""
    out = {}
    for doc in reversed(docs):
        image, commit, sha = _build(doc)
        if image and commit:
            now, files = out.setdefault(doc["rig"]["arm_serial"], (commit, {}))
            if commit == now and sha:
                files.setdefault(image, sha)
    return out


def marked(docs):
    """``docs`` (oldest first), each with ``older``: the one place that decides what is „now"."""
    last, now = {arm: found[-1] for arm, found in changes(docs).items()}, builds(docs)
    for doc in docs:
        when, what = last.get(doc["rig"]["arm_serial"], (None, None))
        commit, files = now.get(doc["rig"]["arm_serial"], ("", {}))
        image, by, sha = _build(doc)
        if when is not None and _when(doc) < when:
            doc["older"] = f"measured before the arm was changed: {what}"
        elif doc["parameters"].get("true_of") != THE_ARM and image and commit and (by != commit or sha and sha != files.get(image, sha)):
            doc["older"] = f"measured with another build of the firmware ({by[:8] or 'it does not say which'}{', other bytes' if by == commit else ''}); the one " \
                           f"that ran last is {commit[:8]}"
        else:
            doc["older"] = None
    return docs


def whole(doc):
    """Did the run come to its end? One that Ctrl+C or a closed window ended, or that left something out, did not."""
    summary = doc["summary"]
    return not any(summary.get(key) for key in ("ended_by", "interrupted", "not_run", "stopped_by"))


def ended(summary):
    """Who ended the run before its end: „Ctrl+C", „a closed console", or a defect. None: nobody did."""
    return summary.get("ended_by") or ("Ctrl+C" if summary.get("interrupted") else None)


def wrong(doc):
    """What the record says is not right, whatever its verdict: a program without a bar never writes „fail", and what stopped it stands in a key of its own.
    ``by_his_end``: what failed only because he pressed Ctrl+C. (``test_native_bench_endings.py::WRITES`` has every program's ways.)"""
    summary = doc["summary"]
    out = [f for f in summary.get("failures") or () if f not in summary.get("by_his_end", ())]
    out += [f"servo {sid}: {f}" for sid, servo in (summary.get("servos") or {}).items() if isinstance(servo, dict) for f in servo.get("failures") or ()]
    if out:
        return out
    crossed = summary.get("stop_rules") or {}
    out = [says.format(summary[key]) for key, says in (("stopped_by", "{}"), ("refused", "refused: {}"), ("reset", "a servo reset: {}"), ("error", "it broke off: {}"))
           if summary.get(key)]
    out += [f"a stop rule crossed: {crossed.get('first')}"] if crossed.get("crossings") else []
    out += [f"servo {summary.get('sid')}: {says}" for key, says in (("restored", "its limits were not put back"), ("torque_off_at_end", "it did not say that it is off"))
            if summary.get(key, True) is False]
    for name, case in (summary.get("cases") or {}).items():
        if not (case.get("energised") or {}).get("ok", True) or case.get("glide_ok") is False:
            out.append(f"{name}: {case.get('message') or case['energised']['message']}")
    if not out and doc["verdict_by_script"] == "fail" and not summary.get("by_his_end"):
        out.append("its verdict is „fail“")
    return out


def damaged(records_dir=None):
    root = record.phase_dir(records_dir)
    return [name for name in (sorted(os.listdir(root)) if os.path.isdir(root) else ())
            if name[0] not in "_." and os.path.isdir(os.path.join(root, name))
            and record.verify_record_folder(os.path.join(root, name))]


def same_build(doc, image, sha256="", commit=""):
    """Did ``doc`` run on this very build? Its version alone does not say so, a rebuilt image has the same: the hash of the file that was
    flashed and the commit that the board named do, where both sides know them."""
    ran, by = (doc["firmware"] or {}).get("sha256", ""), doc["parameters"].get("git_sha", "")
    return doc["parameters"].get("image") == image and not (ran and sha256 and ran != sha256) and not (by and commit and by != commit)


def of(docs, gate, arm_serial, image=None, sha256="", commit="", older=False, **parameters):
    """The records of ``gate`` of this arm as it is now (``older``: also those from before its last change), of this build and with these
    parameters."""
    return [d for d in docs if d["gate"] == gate and d["rig"]["arm_serial"] == arm_serial and (older or not d.get("older"))
            and (image is None or same_build(d, image, sha256, commit))
            and all(d["parameters"].get(k) == v for k, v in parameters.items())]


def newest(docs, gate, arm_serial, image=None, **parameters):
    found = of(docs, gate, arm_serial, image, **parameters)
    return found[-1] if found else None


def holds(docs, arm_serial, pose=None, payload_g=None, older=False):
    """RG-H1's holds (a run of the falls alone is none), of one ``pose``: its name, or a typed pose's five joints."""
    out = []
    for doc in of(docs, "RG-H1", arm_serial, older=older):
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


def signoff_problems(signoff, docs):
    """What an approval rests on that does not carry it: a record that is not there, or one with something NOT MEASURED that no other record it names has measured."""
    if signoff["decision"] != "approved":
        return []
    named = [d for d in docs if d["record_id"] in signoff["record_ids"]]
    measured = cases(named)
    return [f"{name}: there is no such record" for name in signoff["record_ids"] if name not in {d["record_id"] for d in named}] + \
        [f"{d['record_id']}: {case} was NOT MEASURED" for d in named for case in d["summary"].get("not_measured", ()) if case not in measured]


def left(docs, every_case):
    """The cases no record holds without a failure. What the board said it does not have (``hat_arm.NotInFirmware``) is not left: with
    another build it is asked again."""
    done = {case for case, (numbers, _id) in cases(docs).items() if not numbers.get("failures")} | set(not_in_firmware(docs))
    return [c for c in every_case if c not in done]


def not_in_firmware(docs):
    """The cases that this firmware has nothing for, by the newest record that asked."""
    out = {}
    for doc in docs:
        for case in doc["summary"].get("cases", {}):
            out[case] = case in doc["summary"].get("not_in_firmware", ())
    return [case for case, missing in out.items() if missing]
