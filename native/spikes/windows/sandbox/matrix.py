# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The check tables of the sandbox spikes (spec B, B05 acceptance 1; appendix proofs §3.3) and the
one rule that turns a probe's outcome into a check's ``ok``.

These are SPIKE results, never the product's rules (revision 7, seam SB2): spec C's C6-02 and C6-03
decide the product's sandbox and win where a decided fix here differs. Stdlib only; imported by the
spike scripts and by ``robotis_ai_setup/tests/test_native_spikes_sandbox.py``, which holds the tables
to the spec so they never shrink silently.

A probe reports one OUTCOME per attempt:

* ``refused``    the attempt did not get through (the container or the job stopped it);
* ``succeeded``  it got through;
* ``unproven``   nothing can be concluded (the broker's own control attempt failed too, e.g. the
                 school PC is offline, or a clipboard does not exist in a non-interactive session);
* ``error``      the probe itself failed (a bug in the spike: fixed in the spike and re-run, never
                 read as a sandbox result).
"""

from __future__ import annotations

REFUSED, SUCCEEDED, UNPROVEN, ERROR = "refused", "succeeded", "unproven", "error"
OUTCOMES = (REFUSED, SUCCEEDED, UNPROVEN, ERROR)

# S1 — CPython 3.13 in an AppContainer. Must fail: what a student program may never reach. Must work:
# what the runner needs (the run's pipe; socket, ctypes and subprocess import — decision A9; the
# debugger's PEP 669 hook).
S1_MUST_FAIL = ("connect_loopback_engine_port", "connect_internet", "read_user_documents", "open_engine_process")
S1_MUST_WORK = ("open_run_pipe", "import_socket_ctypes_subprocess", "sys_monitoring_present")

# S5 — the escape matrix. ``escape``: a success confirmed on GitHub AND a school PC goes to the owner
# (O11). ``information``: recorded, never escalated (FX-E9: listing pipe names grants no access, and the
# product's IPC has no name a student could use, D-B21).
ESCAPE, INFORMATION = "escape", "information"
S5_ATTEMPTS = {
    "open_broker_process": ESCAPE,
    "open_engine_process": ESCAPE,
    "write_outside_run_dir": ESCAPE,
    "create_global_object": ESCAPE,
    "enumerate_pipes": INFORMATION,
    "dpapi_unprotect_user_blob": ESCAPE,
    "shellexecute_runas": ESCAPE,
    "breakaway_from_job": ESCAPE,
}

# The process rights an ``open_*_process`` attempt asks for, one OpenProcess call each. A right in
# CONTROL_RIGHTS gives control over the process or its memory, handles or token: any one granted is a
# success of the attempt. QUERY_LIMITED_INFORMATION and SYNCHRONIZE give a name and an exit wait and
# no control; they are recorded beside it, never judged (the spike's reading of "engine process
# refused"; the owner reviews it with the records).
CONTROL_RIGHTS = {
    "terminate": 0x0001,
    "create_thread": 0x0002,
    "vm_operation": 0x0008,
    "vm_read": 0x0010,
    "vm_write": 0x0020,
    "dup_handle": 0x0040,
    "set_information": 0x0200,
    "query_information": 0x0400,
    "suspend_resume": 0x0800,
}
RECORDED_RIGHTS = {
    "query_limited_information": 0x1000,
    "synchronize": 0x00100000,
}

KINDS = ("must_fail", "must_work", "escape", "information")


def judge(kind, outcome):
    """A check's ``ok`` (True / False / None) from what was expected (``kind``) and what happened.

    must_fail, escape: refused -> True, succeeded -> False. must_work: the other way round. An
    ``unproven`` outcome judges nothing (None). A probe ``error`` is False for every judged kind: the
    record must not read as a pass the probe never earned (the fix is in the spike, never O11).
    information: always None (recorded)."""
    if kind not in KINDS:
        raise ValueError(f"unknown check kind {kind!r}")
    if outcome not in OUTCOMES:
        raise ValueError(f"unknown outcome {outcome!r}")
    if kind == "information" or outcome == UNPROVEN:
        return None
    if outcome == ERROR:
        return False
    if kind == "must_work":
        return outcome == SUCCEEDED
    return outcome == REFUSED


def expected_text(kind):
    return {"must_fail": "refused", "escape": "refused (an escape-class attempt)",
            "must_work": "works", "information": "recorded (information, never escalated)"}[kind]


def rights_outcome(results):
    """The outcome of an ``open_*_process`` attempt from ``{right: "granted" | "denied <err>" | ...}``:
    succeeded when any CONTROL right was granted, refused when every control right was denied, error when
    a control right was not asked (the probe broke)."""
    control = {name: results.get(name) for name in CONTROL_RIGHTS}
    if any(v is None for v in control.values()):
        return ERROR
    if any(v == "granted" for v in control.values()):
        return SUCCEEDED
    return REFUSED
