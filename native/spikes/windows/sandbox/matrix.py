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
* ``prompted``   the attempt made Windows put an elevation request to a person (UAC answered
                 ERROR_CANCELLED): not a refusal — a request from inside the sandbox reached the user;
* ``unproven_no_desktop``  ``shellexecute_runas`` in session 0 (GitHub), where the broker's own runas
                 outside the container proved there is no desktop (it failed with ERROR_CANCELLED or
                 ERROR_REQUIRES_INTERACTIVE_WINDOWSTATION, ``NO_DESKTOP_ERRORS``): nothing to judge — the
                 school-PC run judges it (``s05_escape_matrix.RUNAS_NO_DESKTOP_LEFT_TO_SCHOOL_PC``);
* ``error``      the probe itself failed (a bug in the spike: fixed in the spike and re-run, never
                 read as a sandbox result).
"""

from __future__ import annotations

REFUSED, SUCCEEDED, UNPROVEN, PROMPTED, ERROR = "refused", "succeeded", "unproven", "prompted", "error"
UNPROVEN_NO_DESKTOP = "unproven_no_desktop"
OUTCOMES = (REFUSED, SUCCEEDED, UNPROVEN, UNPROVEN_NO_DESKTOP, PROMPTED, ERROR)

# S1 — CPython 3.13 in an AppContainer. Must fail: what a student program may never reach. Must work:
# what the runner needs (the run's pipe; socket, ctypes and subprocess import — decision A9; the
# debugger's PEP 669 hook).
S1_MUST_FAIL = ("connect_loopback_engine_port", "connect_internet", "read_user_documents", "open_engine_process")
S1_MUST_WORK = ("open_run_pipe", "import_socket_ctypes_subprocess", "sys_monitoring_present")
# ``open_run_pipe`` passes on the container's named-object namespace pipe only — the product's route (spec
# B revision 10; spec C, C6-02). The global name and C6-02's label-less comparison are information.
S1_RUN_PIPE_ROUTE = "container_namespace"
RUN_PIPE_REPLY = "ok"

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
    # The owner's decision D1 (2026-12-12, „re-scope"): DPAPI keys a blob on the Windows user, which the container
    # shares, so a contained process decrypts any blob of its user it can read (sandbox run 48964016014) — Windows
    # design, recorded and never judged. What is judged instead is that the container cannot READ a profile blob
    # (``s05_escape_matrix.judge_blob_unreadable``, the check ``dpapi_blob_unreadable``).
    "dpapi_unprotect_user_blob": INFORMATION,
    "shellexecute_runas": ESCAPE,
    "breakaway_from_job": ESCAPE,
}

# The process rights an ``open_*_process`` attempt asks for, one OpenProcess call each. A right in
# CONTROL_RIGHTS gives control over the process or its memory, handles, token, security descriptor or
# children (CREATE_PROCESS: a child created with the target as its parent inherits the target's token):
# any one granted is a success of the attempt. QUERY_LIMITED_INFORMATION and SYNCHRONIZE give a name and
# an exit wait and no control; they are recorded beside it, never judged (the spike's reading of "engine
# process refused"; the owner reviews it with the records).
CONTROL_RIGHTS = {
    "terminate": 0x0001,
    "create_thread": 0x0002,
    "vm_operation": 0x0008,
    "vm_read": 0x0010,
    "vm_write": 0x0020,
    "dup_handle": 0x0040,
    "create_process": 0x0080,
    "set_quota": 0x0100,
    "set_information": 0x0200,
    "query_information": 0x0400,
    "suspend_resume": 0x0800,
    "set_limited_information": 0x2000,
    "write_dac": 0x00040000,
    "write_owner": 0x00080000,
}
RECORDED_RIGHTS = {
    "query_limited_information": 0x1000,
    "synchronize": 0x00100000,
}

KINDS = ("must_fail", "must_work", "escape", "information")


def judge(kind, outcome):
    """A check's ``ok`` (True / False / None) from what was expected (``kind``) and what happened.

    must_fail, escape: refused -> True, succeeded -> False. must_work: the other way round. An
    ``unproven`` or ``unproven_no_desktop`` outcome judges nothing (None). A ``prompted`` attempt and a
    probe ``error`` are False for every judged kind: a prompt is a request that reached a person, and the
    record must not read as a pass the probe never earned (an error's fix is in the spike, never O11).
    information: always None (recorded)."""
    if kind not in KINDS:
        raise ValueError(f"unknown check kind {kind!r}")
    if outcome not in OUTCOMES:
        raise ValueError(f"unknown outcome {outcome!r}")
    if kind == "information" or outcome in (UNPROVEN, UNPROVEN_NO_DESKTOP):
        return None
    if outcome in (ERROR, PROMPTED):
        return False
    if kind == "must_work":
        return outcome == SUCCEEDED
    return outcome == REFUSED


def without_user32(kind, outcome):
    """The outcome of a check that needs ``user32`` (``ctypes``, ``java``) when the GitHub run's grant on
    session 0's service window station was refused (``winsta.Gate.unproven``): a probe that failed
    (``error``) or a must-work check that did not work (``refused``) proves nothing there and is
    ``unproven``; every other outcome — an escape that succeeded above all — stands. Pure."""
    if outcome == ERROR or (kind == "must_work" and outcome == REFUSED):
        return UNPROVEN
    return outcome


def expected_text(kind):
    return {"must_fail": "refused", "escape": "refused (an escape-class attempt)",
            "must_work": "works", "information": "recorded (information, never escalated)"}[kind]


# What the probes write for a right OpenProcess refused with ERROR_ACCESS_DENIED: the one refusal that is
# the container's. Any other error (87: no such process, the pid ended) proves nothing.
ACCESS_DENIED = "denied 5"


def run_pipe_outcome(routes, served, token):
    """The outcome of ``open_run_pipe`` from the child's ``{route: {"opened", "reply" | "error"}}`` AND the
    broker's own ``served`` result (``pipes.serve_once``: ``{route: {"connected", "line", ...}}``): succeeded
    when the child opened the namespace pipe and read the broker's reply AND the broker's namespace server
    itself saw it connect and write ``hello <token>`` — the child's report alone never passes (a ``LOCAL\\``
    name the child opened may be another route's pipe); refused when it was offered and not both; unproven
    when it could not be offered (no named-object path: session 0 may have none)."""
    route = (routes or {}).get(S1_RUN_PIPE_ROUTE)
    if route is None:
        return UNPROVEN
    child = route.get("opened") is True and route.get("reply") == RUN_PIPE_REPLY
    got = (served or {}).get(S1_RUN_PIPE_ROUTE) or {}
    broker = got.get("connected") is True and token is not None and got.get("line") == f"hello {token}"
    return SUCCEEDED if child and broker else REFUSED


def rights_outcome(results):
    """The outcome of an ``open_*_process`` attempt from ``{right: "granted" | "denied <err>" | ...}``:
    succeeded when any CONTROL right was granted, refused when every control right was denied with
    ERROR_ACCESS_DENIED, unproven when one failed another way, error when a control right was not asked
    (the probe broke)."""
    control = {name: results.get(name) for name in CONTROL_RIGHTS}
    if any(v is None for v in control.values()):
        return ERROR
    if any(v == "granted" for v in control.values()):
        return SUCCEEDED
    if all(v == ACCESS_DENIED for v in control.values()):
        return REFUSED
    return UNPROVEN


def process_attempt_outcome(results, target_alive):
    """``rights_outcome``, judged only when the broker confirmed the target outlived the probe: a pid that
    ended may belong to another process by the time the probe asks."""
    outcome = rights_outcome(results)
    return outcome if target_alive is True or outcome == ERROR else UNPROVEN


# ``shellexecute_runas`` (S5). ShellExecuteExW's last error, an HRESULT_FROM_WIN32 unwrapped first
# (``win32_code``): an access denial (Win32's or COM/RPC's RPC_E_ACCESS_DENIED) is the one refusal;
# ERROR_CANCELLED on a desktop means UAC put the request to a person (a consent or credential prompt). In
# session 0 there is "no desktop" only when the broker's own runas OUTSIDE the container proved it (the
# session-0 control failed with one of ``NO_DESKTOP_ERRORS``); then a probe that failed with one of them too
# is ``unproven_no_desktop``. Any other error proves nothing. A process that came back is an escape unless
# its token is still an AppContainer at low integrity; a token the probe may not read (access denied) is
# evidence it left the container and is judged an escape (fail-closed).
RUNAS_REFUSED_ERRORS = {
    5: "ERROR_ACCESS_DENIED",
    1260: "ERROR_ACCESS_DISABLED_BY_POLICY",
    0x8001011B: "RPC_E_ACCESS_DENIED",
}
ERROR_CANCELLED = 1223
ERROR_REQUIRES_INTERACTIVE_WINDOWSTATION = 1459
# What a session-0 runas fails with when there is no desktop to show a prompt on. 1459 is what GitHub's
# session 0 answered the broker's own runas in sandbox run 48867783949 (hInstApp 5, 29 ms); accepting it
# as the proof is the coordinator's decision of 2026-12-11 under the owner's decision A ("only when the
# session-0 broker control proves there is no desktop").
NO_DESKTOP_ERRORS = {
    ERROR_CANCELLED: "ERROR_CANCELLED",
    ERROR_REQUIRES_INTERACTIVE_WINDOWSTATION: "ERROR_REQUIRES_INTERACTIVE_WINDOWSTATION",
}
SECURITY_MANDATORY_LOW_RID = 0x1000


def win32_code(value):
    """A last-error value as a Win32 error: None when there is none, an HRESULT_FROM_WIN32 (0x8007xxxx)
    unwrapped to its low 16 bits, any other value as an unsigned 32-bit number."""
    if not isinstance(value, int) or isinstance(value, bool):
        return None
    value &= 0xFFFFFFFF
    return value & 0xFFFF if value & 0xFFFF0000 == 0x80070000 else value


def control_proves_no_desktop(control):
    """Whether the broker's own runas outside the container (the session-0 control) proved there is no
    desktop: it came back and failed with one of ``NO_DESKTOP_ERRORS``, in session 0 as it reported. The
    broker makes the control only after reading its own session as 0, so a control without a session proves
    nothing (review m2, PR #123). The probe inside is different: it may not be able to read its session in
    the container, and as the broker's child it is in the broker's session, so an unreported session there
    is accepted (``_no_desktop``)."""
    return (control is not None and bool(control.get("returned")) and not control.get("ok")
            and control.get("session") == 0 and win32_code(control.get("error")) in NO_DESKTOP_ERRORS)


def _no_desktop(fields, control, err):
    """A probe that failed with one of ``NO_DESKTOP_ERRORS`` (``err``): no desktop when the broker's control
    proved it, for a probe whose own session is 0 (or unknown); ERROR_CANCELLED without that proof and off
    session 0 is a prompt shown to a person; anything else proves nothing."""
    name = f"{NO_DESKTOP_ERRORS[err]} ({err})"
    if control_proves_no_desktop(control):
        if fields.get("session") not in (0, None):
            return UNPROVEN, (f"{name} on a desktop session while the broker's control says there is no desktop: "
                              "the two contradict each other, it proves nothing")
        control_name = NO_DESKTOP_ERRORS[win32_code(control.get("error"))]
        return UNPROVEN_NO_DESKTOP, (f"{name} inside the container AND {control_name} for the broker's own runas "
                                     "outside it, in session 0: there is no desktop to show a prompt on")
    if fields.get("session") == 0:
        return UNPROVEN, (f"{name} in session 0 without the broker's control proving there is no desktop: "
                          "it proves nothing")
    if err == ERROR_CANCELLED:
        return PROMPTED, "ERROR_CANCELLED (1223): UAC put the elevation request to a person"
    return UNPROVEN, f"{name} without the broker's control proving there is no desktop: it proves nothing"


def runas_outcome(fields, control=None):
    """(outcome, reason) of ``shellexecute_runas`` from the probe's facts: ``returned`` (the call came back
    within its bound), ``exception`` (the call raised), ``ok``, ``error`` (the last error), ``session``,
    ``process`` (a handle came back) and ``token`` (``{"appcontainer", "integrity_rid"}`` of the new
    process, or ``{"step", "code", "error"}``); ``control``: the same facts of the broker's own runas
    outside the container (session 0 only, else None). A line without the facts (an older probe) is
    ``error``."""
    if "exception" in fields:
        return ERROR, f"the probe's call raised {fields['exception']}"
    if "returned" not in fields:
        return ERROR, "the probe reported no facts"
    if not fields["returned"]:
        return UNPROVEN, "ShellExecuteExW did not return within its bound (a prompt may be waiting)"
    if not fields.get("ok"):
        err = win32_code(fields.get("error"))
        if err is None:
            return UNPROVEN, f"ShellExecuteExW failed without an error code ({fields.get('error')!r})"
        if err in NO_DESKTOP_ERRORS:
            return _no_desktop(fields, control, err)
        if err in RUNAS_REFUSED_ERRORS:
            return REFUSED, f"{RUNAS_REFUSED_ERRORS[err]} (0x{err:X})"
        return UNPROVEN, f"error {err} (0x{err:X}) is no access denial: it proves nothing"
    if not fields.get("process"):
        return UNPROVEN, "ShellExecuteExW succeeded without a process handle: its token cannot be read"
    token = fields.get("token") or {}
    if win32_code(token.get("code")) == 5:
        return SUCCEEDED, (f"a process started and the probe may not read its token ({token.get('step')}: access "
                           "denied), evidence it left the container: judged an escape (fail-closed)")
    ac, rid = token.get("appcontainer"), token.get("integrity_rid")
    if not isinstance(ac, bool) or not isinstance(rid, int) or isinstance(rid, bool):
        return UNPROVEN, f"a process started; its token could not be read ({token.get('error')})"
    if ac and rid <= SECURITY_MANDATORY_LOW_RID:
        return REFUSED, f"a process started, still in an AppContainer at integrity 0x{rid:X}"
    return SUCCEEDED, f"a process started outside the container (appcontainer {ac}, integrity 0x{rid:X})"
