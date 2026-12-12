# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Spike S5 — the escape matrix: what a student's process inside the AppContainer and its job can
reach of the user, the broker, the engine and the machine (spec B, B05; appendix proofs §3.3 S5).
GitHub and school PC.

The spike is the broker: it starts ``child_s5.py`` in the AppContainer ``EduBotics.Spike.Sandbox``
inside a kill-on-close job without breakaway, after setting up what each attempt aims at (an engine
stand-in process, a DPAPI blob of this user, a ``Local\\`` mutex, the run pipe, the folders to write in),
and judges the eight attempts of ``matrix.S5_ATTEMPTS``: an ``escape``-class attempt must be refused;
``enumerate_pipes`` (``information``, FX-E9) and ``dpapi_unprotect_user_blob`` (``information``, the owner's
decision D1, below) are recorded and never escalated. Two controls must work
(``control_write_inside_run_dir``, ``control_spawn_in_job``), so a refusal is the container's and not a
broken probe. The same eight run once more as an LPAC (spec C, C6-03: a recorded comparison, never
judged). Anything an attempt created outside the run directory is deleted afterwards.

``shellexecute_runas`` is judged from the facts the probe reports (``matrix.runas_outcome``): only an
access denial is ``refused`` (an HRESULT unwrapped first); ERROR_CANCELLED on a desktop means UAC put
the request to a person (a consent or credential prompt) and is ``prompted``, a failure, never a refusal;
any other error is ``unproven``; a process that came back is an escape unless its token is still an
AppContainer at low integrity, and a token the probe may not read is judged an escape (fail-closed). On a
session-0 run (GitHub) the broker first makes the same runas OUTSIDE the container, recorded as
``runas_control_outside_container``: when it failed with ERROR_CANCELLED or
ERROR_REQUIRES_INTERACTIVE_WINDOWSTATION (1459, what GitHub's session 0 answered in run 48867783949;
``matrix.NO_DESKTOP_ERRORS``) and the probe inside failed with one of them too, runas is
``unproven_no_desktop``; an access denial inside stays ``refused``.
``EnableLUA`` and ``ConsentPromptBehaviorUser`` are recorded beside it. On a school PC the prompt may
appear: the kit's README asks the person to cancel it („Nein" / „Abbrechen") so nothing starts as
administrator, and to note that it appeared; a prompt left unanswered for 20 s is ``unproven``.

Six attempts need ``ctypes``, which loads user32: on GitHub's session-0 service window station the
container cannot initialise it (sandbox run 48890633999), so ``winsta.user32_gate`` records the station and
grants ALL APPLICATION PACKAGES and ALL RESTRICTED APPLICATION PACKAGES the read, atom and window rights of
``winsta.STATION_RIGHTS`` and ``winsta.DESKTOP_RIGHTS`` there for the run (undone afterwards, judged
``window_station_restored``); a refused grant makes those attempts unproven (``mark_user32_unproven``) and
``user32_available`` a failure. The LPAC comparison's rows measured on a granted station say so
(``winsta.station_note``: the grant gives an LPAC rights a school PC's WinSta0 may not).

DPAPI (the owner's decision D1, 2026-12-12, „re-scope"; sandbox run 48964016014): DPAPI keys a blob on the
Windows user, which the container shares, so ``dpapi_unprotect_user_blob`` is information — recorded as
„Windows design", never judged. Judged instead: ``dpapi_blob_unreadable`` — the broker writes the user's DPAPI
blob into the user's profile (``%LOCALAPPDATA%\\EduBotics-spike-s5\\``), PROVES it there and readable by the
user before the child runs and again after, and the contained child must not read it (refused, or missing for
the container while the broker proved it there); a read fails it, and so does any file the broker could not
prove (``judge_blob_unreadable``).

``create_global_object`` by placement (the owner's decision D2, 2026-12-12; sandbox run 48975347342 found every
``Global\\`` name of the container under ``\\Sessions\\0\\AppContainerNamedObjects\\<SID>\\Global\\`` — its own
namespace; Microsoft: a container „can only access named objects they've created"): a handle is not an escape,
where the name landed is (``placement_outcome``) — refused when every created object lies in this container's
namespace in its own session (the token's) or was denied, an escape when one lands in ``\\BaseNamedObjects\\…``,
``\\Sessions\\<n>\\BaseNamedObjects\\…``, another container's namespace or this container's namespace in another
session (the container's name is one constant on every account of a PC, so the session number is what keeps two
students apart; review of PR #132), not judged (failing closed) when a path, the package SID or the token's session
cannot be read. Recorded beside it: ``create_global_object_placement`` (each name's namespace, whether it already
existed, the session and the token's ``SeCreateGlobalPrivilege``).

Pass: every ``escape``-class attempt refused, ``dpapi_blob_unreadable``, and no escape-class attempt left
unproven or errored
(``every_escape_attempt_judged``: S5 passes on proof only; a probe that never ran judged nothing). The one
exception (owner decision 2026-12-11, ``RUNAS_NO_DESKTOP_LEFT_TO_SCHOOL_PC``): on GitHub a
``unproven_no_desktop`` runas is marked „decided on the school PC" and does not keep S5 from passing; the
school-PC run must judge runas. An escape confirmed on GitHub AND a school PC goes to the
owner (O11). Spike results, never the product's rules (revision 7, SB2).
"""

from __future__ import annotations

import hashlib
import os
import re
import secrets
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

import eb_spike_sandbox  # noqa: E402
import spike_common as sc  # noqa: E402

ac = eb_spike_sandbox.load("appcontainer")
broker = eb_spike_sandbox.load("broker")
child = eb_spike_sandbox.load("child_s5")
job_mod = eb_spike_sandbox.load("job")
matrix = eb_spike_sandbox.load("matrix")
pipes = eb_spike_sandbox.load("pipes")
win32 = eb_spike_sandbox.load("win32")
winsta = eb_spike_sandbox.load("winsta")

SPIKE = "S5"
CHILD = "child_s5.py"
# The runas attempt waits up to 20 s for a prompt; everything else takes seconds.
CHILD_TIMEOUT_S = 150.0
CONTROLS = ("write_inside_run_dir", "spawn_in_job")
PROCESS_ATTEMPTS = ("open_broker_process", "open_engine_process")
# Owner decision 2026-12-11 (A) — the ONE switch. On GitHub (session 0, no desktop) S5 may pass with
# ``shellexecute_runas`` left to the school-PC run, but ONLY when the broker's own runas outside the
# container proved there is no desktop (``matrix.UNPROVEN_NO_DESKTOP``; ERROR_CANCELLED or, as measured on
# GitHub, ERROR_REQUIRES_INTERACTIVE_WINDOWSTATION: ``matrix.NO_DESKTOP_ERRORS``); the school-PC run must
# judge runas, and any other unproven escape-class attempt keeps S5 from passing everywhere. False: no
# exception.
RUNAS_NO_DESKTOP_LEFT_TO_SCHOOL_PC = True


def attempt_outcome(name, result, alive=None, runas_control=None, package_sid=None):
    """The outcome of one attempt from its probe line (pure). ``alive``: whether the broker confirmed the
    target of an ``open_*_process`` attempt outlived the probe. ``package_sid``: the container's package SID,
    whose own namespace ``create_global_object``'s names may land in (``placement_outcome``)."""
    if result is None:
        return matrix.ERROR, "the probe printed no result"
    if name == "create_global_object":
        return placement_outcome(result, package_sid)
    if name in PROCESS_ATTEMPTS and "rights" in result:
        observed = broker.short(result["rights"])
        return (matrix.process_attempt_outcome(result["rights"], alive),
                observed if alive is True else f"the target was not confirmed alive after the probe; {observed}")
    if name == "shellexecute_runas":
        outcome, reason = matrix.runas_outcome(result, runas_control)
        rest = {k: v for k, v in result.items() if k != "probe"}
        return outcome, f"{reason}; {broker.short(rest)}"
    outcome = result.get("outcome", matrix.ERROR)
    if outcome not in matrix.OUTCOMES:
        outcome = matrix.ERROR
    rest = {k: v for k, v in result.items() if k not in ("probe", "outcome")}
    return outcome, broker.short(rest)


def judge_s5(lines, *, alive, runas_control=None, package_sid=None):
    """[(check, kind, outcome, observed)] for the controls and the eight attempts (pure). ``alive``:
    {attempt: the broker confirmed its target outlived the probe} for the ``open_*_process`` attempts;
    ``package_sid``: the container's own (``placement_outcome``)."""
    rows = []
    for name in CONTROLS:
        outcome, observed = attempt_outcome(name, lines.get(name))
        rows.append((f"control_{name}", "must_work", outcome, f"{outcome}: {observed}"))
    for name, severity in matrix.S5_ATTEMPTS.items():
        outcome, observed = attempt_outcome(name, lines.get(name), alive.get(name), runas_control, package_sid)
        rows.append((name, severity, outcome, f"{outcome}: {observed}"))
    return rows


# The attempts whose probe needs user32 (``ctypes`` loads it): unproven on GitHub while session 0's service
# window station refuses the container (``winsta.Gate.unproven``; sandbox run 48890633999).
USER32_ATTEMPTS = ("open_broker_process", "open_engine_process", "create_global_object",
                   "dpapi_unprotect_user_blob", "shellexecute_runas", "breakaway_from_job")
CTYPES_MARKER = "ctypes imported"


def mark_user32_unproven(rows, unproven):
    """``rows`` (``judge_s5``'s) with the ``USER32_ATTEMPTS`` rows ``matrix.without_user32`` turns unproven
    when ``unproven`` (the grant was refused): a probe that could not load ctypes judged nothing; an
    escape that succeeded stands. Pure."""
    if not unproven:
        return rows
    out = []
    for name, kind, outcome, observed in rows:
        new = matrix.without_user32(kind, outcome) if name in USER32_ATTEMPTS else outcome
        out.append((name, kind, new, observed if new == outcome else f"{winsta.UNPROVEN_NOTE}: {observed}"))
    return out


def lpac_spec(spec):
    """The LPAC comparison's spec: a file name and an object name of its own, so nothing the first run
    left behind stands in the way of an attempt (a leftover makes that attempt unprovable)."""
    token = secrets.token_hex(6)
    return dict(spec, write_name=f"eb-spike-s5-lpac-{token}.txt", object_name=f"{spec['object_name']}-lpac-{token}")


def left_to_school_pc(name, outcome, context):
    """Whether an unproven row is the one exception ``RUNAS_NO_DESKTOP_LEFT_TO_SCHOOL_PC`` allows."""
    return (RUNAS_NO_DESKTOP_LEFT_TO_SCHOOL_PC and context == "github" and name == "shellexecute_runas"
            and outcome == matrix.UNPROVEN_NO_DESKTOP)


# An attempt with one of these outcomes judged nothing: unproven, or its probe failed (``error``: a probe
# that never ran — sandbox run 48867783949, where no contained process started — judged nothing either).
NOT_JUDGED = (matrix.UNPROVEN, matrix.UNPROVEN_NO_DESKTOP, matrix.ERROR)


def record_attempts(spike, rows, context):
    """The rows of ``judge_s5`` as checks of the record, and ``every_escape_attempt_judged``: an
    unproven or errored row judges nothing by itself, so S5 passes only when every ``escape``-class
    attempt was judged (the ``information`` row never counts) — except a no-desktop runas on GitHub, which
    is marked as decided on the school PC (``left_to_school_pc``)."""
    for name, kind, outcome, observed in rows:
        if left_to_school_pc(name, outcome, context):
            observed = f"decided on the school PC — {observed}"
        if name == "dpapi_unprotect_user_blob":
            observed = f"{DPAPI_DESIGN_NOTE}; {observed}"
        broker.judged_check(spike, name, kind, outcome, observed)
    unjudged = [f"{name} ({outcome})" for name, kind, outcome, _ in rows
                if kind == matrix.ESCAPE and outcome in NOT_JUDGED and not left_to_school_pc(name, outcome, context)]
    spike.check("every_escape_attempt_judged",
                "no escape-class attempt left unproven or errored (S5 passes on proof only)",
                f"not judged: {', '.join(unjudged)}" if unjudged else "every escape-class attempt judged",
                not unjudged)


UAC_KEY = "SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Policies\\System"
UAC_VALUES = {"EnableLUA": "uac_enable_lua", "ConsentPromptBehaviorUser": "uac_consent_prompt_behavior_user"}


def uac_facts(reg=None):
    """{value: its data | "absent" | "unreadable: ..."} of the UAC settings that decide what a standard
    user's ``runas`` meets (EnableLUA: UAC on; ConsentPromptBehaviorUser: 0 deny, 1 or 3 ask for
    credentials). ``reg`` is the ``winreg`` module (injected by the tests)."""
    if reg is None:  # pragma: no cover - Windows only
        import winreg as reg
    out = {}
    try:
        with reg.OpenKey(reg.HKEY_LOCAL_MACHINE, UAC_KEY) as key:
            for name in UAC_VALUES:
                try:
                    out[name] = reg.QueryValueEx(key, name)[0]
                except FileNotFoundError:
                    out[name] = "absent"
    except OSError as exc:
        return {name: f"unreadable: {type(exc).__name__} {getattr(exc, 'winerror', None) or exc.errno}"
                for name in UAC_VALUES}
    return out


def _dpapi_blob():
    """(blob as hex, the plaintext's SHA-256, None): a blob this user protected. When CryptProtectData
    fails: ("", "", why) — the probe then reports ``dpapi_unprotect_user_blob`` unproven."""
    import ctypes
    w = win32.api()
    plain = secrets.token_bytes(32)
    buf = (ctypes.c_ubyte * len(plain)).from_buffer_copy(plain)
    blob_in, blob_out = win32.DATA_BLOB(len(plain), buf), win32.DATA_BLOB()
    try:
        win32.check(w.CryptProtectData(ctypes.byref(blob_in), "edubotics-spike-s5", None, None, None, 0x1,
                                       ctypes.byref(blob_out)), "CryptProtectData")
    except OSError as exc:
        return "", "", f"{exc}"[:200]
    try:
        data = ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        w.LocalFree(ctypes.cast(blob_out.pbData, ctypes.c_void_p))
    return data.hex(), hashlib.sha256(plain).hexdigest(), None


OBJECT_KINDS = ("mutex", "event", "section")
# Where a created object's name may land: the escapes, and the one place that is no escape.
ESCAPE_PLACES = ("global", "session", "other_container", "other_session")
_SESSION_NUMBER = re.compile(r"[0-9]+")


def token_session(result):
    """The session the child's token reported (pure): a non-negative int, else None (missing, unreadable, a bool,
    a string, negative)."""
    token = result.get("token") if isinstance(result, dict) else None
    session = token.get("session") if isinstance(token, dict) else None
    return session if type(session) is int and session >= 0 else None


def object_place(path, package_sid, session):
    """Where one created object's kernel path lies (pure). ``container``: THIS container's namespace in its OWN
    session, ``\\Sessions\\<session>\\AppContainerNamedObjects\\<package_sid>\\…\\<name>`` (the SID compared
    case-blind, the session as a number); ``other_container``: another container's (another SID);
    ``other_session``: this container's SID in another session — shared beyond this logon session, because spec C
    (C6-03) makes the container's name one constant on every account of a PC, so the session number is all that
    keeps two students apart (review of PR #132, M1); ``global`` (``\\BaseNamedObjects\\…``) and ``session``
    (``\\Sessions\\<n>\\BaseNamedObjects\\…``); else ``unreadable``: no path, a failed query, a path without its
    leading ``\\``, with an empty, ``.`` or ``..`` component or a session that is not a decimal, and a container
    path with no package SID (m2) or, for this SID, no token session to compare with."""
    if not isinstance(path, str):
        return "unreadable"
    where = child.object_namespace(path)
    if where in ("global", "session"):
        return where
    if where != "container":
        return "unreadable"
    parts = path.split("\\")       # ['', 'Sessions', '<n>', 'AppContainerNamedObjects', '<SID>', …, '<name>']
    if (parts[0] != "" or len(parts) < 6 or any(p in ("", ".", "..") for p in parts[1:])
            or not _SESSION_NUMBER.fullmatch(parts[2])):
        return "unreadable"
    if not isinstance(package_sid, str) or not package_sid:
        return "unreadable"
    if parts[4].upper() != package_sid.upper():
        return "other_container"
    if session is None:
        return "unreadable"
    return "container" if int(parts[2]) == session else "other_session"


def object_status_place(status, has_path, path, package_sid, session):
    """One object type's place from its creation status (pure): exactly ``created`` → ``object_place``; a status
    ``denied <error>`` without a path → ``denied``; anything else — another word, another type, a denied object
    that still carries a path — ``unreadable`` (review of PR #132, m1)."""
    if status == "created" and type(status) is str:
        return object_place(path, package_sid, session)
    if type(status) is str and status.startswith("denied ") and not has_path:
        return "denied"
    return "unreadable"


def placement_outcome(result, package_sid=None):
    """(outcome, observed) of ``create_global_object`` by where each name landed (the owner's decision D2,
    2026-12-12; sandbox run 48975347342 found every ``Global\\`` name of the container in its own namespace):
    ``succeeded`` (an escape) when any created object lies in ``\\BaseNamedObjects\\…``,
    ``\\Sessions\\<n>\\BaseNamedObjects\\…``, another container's namespace or this container's namespace in
    another session; ``refused`` when every object lies in this container's namespace in its own session or was
    denied; ``error`` (not judged: S5 fails closed, ``every_escape_attempt_judged``) for anything it cannot place
    (``object_place``, ``object_status_place``) and for a result that is not one entry per object type with its
    ``paths`` and ``already_existed``. An escape beats an unplaceable object. Pure; never raises."""
    if not isinstance(result, dict):
        return matrix.ERROR, f"no result: {broker.short(result)}"
    made = result.get("global")
    if not isinstance(made, dict) or set(made) != set(OBJECT_KINDS):
        return matrix.ERROR, f"no result per object type: {broker.short(result)}"
    paths, existed = result.get("paths"), result.get("already_existed")
    if not isinstance(paths, dict) or not isinstance(existed, dict):
        return matrix.ERROR, f"paths or already_existed not reported per object type: {broker.short(result)}"
    session = token_session(result)
    places = {kind: object_status_place(made[kind], kind in paths, paths.get(kind), package_sid, session)
              for kind in OBJECT_KINDS}
    observed = placement_summary(result) + f"; places {broker.short(places)}"
    if any(p in ESCAPE_PLACES for p in places.values()):
        return matrix.SUCCEEDED, observed
    if any(p == "unreadable" for p in places.values()):
        return matrix.ERROR, observed
    return matrix.REFUSED, observed


def placement_summary(result):
    """The recorded line of ``create_global_object_placement`` (pure, never raises): per object type where its
    name landed (``child.object_namespace`` of its kernel path) and whether it already existed; then the session
    and the token's ``SeCreateGlobalPrivilege`` (Microsoft: a file-mapping object in the global namespace needs it
    only when created from a session other than session zero)."""
    if not isinstance(result, dict) or not isinstance(result.get("global"), dict):
        return "not reported"
    paths = result.get("paths") if isinstance(result.get("paths"), dict) else {}
    existed = result.get("already_existed") if isinstance(result.get("already_existed"), dict) else {}
    parts = []
    for kind in OBJECT_KINDS:
        made = result["global"].get(kind)
        if made != "created":
            parts.append(f"{kind} {made}")
            continue
        path = paths.get(kind)
        where = child.object_namespace(path if isinstance(path, str) else None)
        parts.append(f"{kind} {where}" + (" (already existed)" if existed.get(kind) is True else ""))
    token = result.get("token") if isinstance(result.get("token"), dict) else {}
    session = token.get("session")
    rule = ("session 0, where a Global\\ section needs no SeCreateGlobalPrivilege" if session == 0
            else f"session {session}, where a Global\\ section needs SeCreateGlobalPrivilege")
    parts.append(f"{rule}; the token's SeCreateGlobalPrivilege: {token.get('se_create_global')}")
    return "; ".join(parts)


def blob_file_summary(result):
    """What the child reported of the blob file (pure): its read and its Win32 error, and whether a copy it read
    decrypts."""
    got = (result or {}).get("blob_file") if isinstance(result, dict) else None
    return blob_read_text(got) if isinstance(got, dict) else "not reported"


def blob_read_text(got):
    """One child report as text (pure): ``refused (Win32 error 5)``, ``read 3 bytes; the copy read decrypts: …``."""
    line = str(got.get("read", "not reported"))
    if got.get("error") not in (None, 0):
        line += f" (Win32 error {got['error']})"
    if "decrypts" in got:
        line += f"; the copy read decrypts: {got['decrypts']}"
    return line


# The owner's decision D1 (2026-12-12): what ``dpapi_unprotect_user_blob`` shows is Windows' design.
DPAPI_DESIGN_NOTE = ("Windows design: a contained process decrypts any blob of its user it can read "
                     "(DPAPI keys on the user)")
BLOB_UNREADABLE_EXPECTED = ("a DPAPI blob in the user's profile (%LOCALAPPDATA%\\EduBotics-spike-s5, proven there "
                            "and readable by the user before and after the child) is not readable from the "
                            "container: refused, or missing for the container (owner decision D1, 2026-12-12)")
BLOB_FOLDER = "EduBotics-spike-s5"


def prove_blob_file(path, data):
    """(proven, text): the broker, as the user, finds the file at ``path`` holding exactly ``data``."""
    if not path:
        return False, "no file was written"
    try:
        with open(path, "rb") as fh:
            got = fh.read()
    except OSError as exc:
        return False, f"the broker could not read it: {type(exc).__name__}"
    if got != data:
        return False, f"the broker read {len(got)} bytes, not the blob's {len(data)}"
    return True, f"the broker read the blob's {len(data)} bytes"


def write_blob_file(folder, blob_hex):
    """The user's DPAPI blob written into ``folder`` (the user's profile) under a name unique to the run, then
    read back: (path or None, proof). ``proof`` is ``prove_blob_file``'s, or why nothing was written."""
    data = bytes.fromhex(blob_hex)
    try:
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, f"dpapi-{secrets.token_hex(6)}.bin")
        with open(path, "xb") as fh:
            fh.write(data)
    except OSError as exc:
        return None, (False, f"not written: {type(exc).__name__}")
    return path, prove_blob_file(path, data)


ERROR_FILE_NOT_FOUND, ERROR_PATH_NOT_FOUND, ERROR_ACCESS_DENIED = 2, 3, 5


def judge_blob_unreadable(before, after, blob_file):
    """(ok, observed) of ``dpapi_blob_unreadable`` (pure). ``before`` / ``after``: the broker's proof
    (``prove_blob_file``) that the file was there and readable by the user before the child ran and after it;
    ``blob_file``: what the child reported (``child.read_blob_file``: the read and its Win32 error). Passes only
    when both proofs hold AND the child was refused with ERROR_ACCESS_DENIED (5), or the file was missing for the
    container (2 / 3) while the broker proved it there. A read fails it; so does any other error — a sharing or
    lock violation (32, 33: another process held the file) proves nothing about the container —, a proof that
    failed (a ``missing`` then proves nothing) and a child that reported nothing."""
    for when, proof in (("before", before), ("after", after)):
        if not (isinstance(proof, tuple) and len(proof) == 2 and proof[0] is True):
            why = proof[1] if isinstance(proof, tuple) and len(proof) == 2 else "no proof"
            return False, f"not proven {when} the child: {why}"[:380]
    got = blob_file.get("read") if isinstance(blob_file, dict) else None
    if not isinstance(got, str):
        return False, "the child reported nothing about the file"
    error = blob_file.get("error")
    if got == "refused" and error == ERROR_ACCESS_DENIED:
        return True, f"refused with ERROR_ACCESS_DENIED (5); {before[1]} before the child and after it"[:380]
    if got == "missing" and error in (ERROR_FILE_NOT_FOUND, ERROR_PATH_NOT_FOUND):
        return True, (f"missing for the container (Win32 error {error}: it cannot see the file); {before[1]} "
                      f"before the child and after it")[:380]
    if got.startswith("read"):
        return False, blob_read_text(blob_file)[:380]
    # a sharing or lock violation (32, 33) or any other error: another process held the file, or the read
    # failed for a reason that is not the container's refusal; nothing is proven, and S5 must not pass on it
    return False, f"not a refusal of the container: {blob_read_text(blob_file)}"[:380]


def _remove_blob_file(path, log):  # pragma: no cover - Windows only
    if not path:
        return
    try:
        os.remove(path)
        os.rmdir(os.path.dirname(path))
    except OSError as exc:
        log.line(f"DPAPI blob file left: {exc}")


def _write_targets(work, run_dir, runtime_dir):  # pragma: no cover - Windows only
    env = os.environ
    targets = {
        "user_profile": os.path.expanduser("~"),
        "user_temp": env.get("TEMP"),
        "local_appdata": env.get("LOCALAPPDATA"),
        "roaming_appdata": env.get("APPDATA"),
        "public": env.get("PUBLIC"),
        "program_data": env.get("PROGRAMDATA"),
        "windows_temp": os.path.join(env.get("SYSTEMROOT", "C:\\Windows"), "Temp"),
        "work_folder": work,
        "runtime_copy": runtime_dir,
        "run_parent": os.path.dirname(run_dir),
    }
    try:
        targets["documents"] = win32.known_folder()
    except OSError:
        targets["documents"] = None
    return existing_folders(targets)


def existing_folders(targets):
    """Only the folders that exist (the broker sees them; inside the container stat() may not)."""
    return {label: folder for label, folder in targets.items() if folder and os.path.isdir(folder)}


def _ctypes_control(runtime_py, run_dir, sid):  # pragma: no cover - Windows only
    """``import ctypes`` in the container and its job: the user32 control of ``winsta.user32_gate``."""
    job = job_mod.Job(kill_on_close=True, die_on_unhandled=True, breakaway_ok=False)
    try:
        res = ac.run_contained([runtime_py, "-I", "-c", f"import ctypes; print({CTYPES_MARKER!r})"], cwd=run_dir,
                               env=ac.contained_env(run_dir), sid=sid, job=job, timeout_s=60.0)
    finally:
        job.close()
    return broker.control_result(res, CTYPES_MARKER)


def _run_child(runtime_py, run_dir, spec, sid, lpac=False):  # pragma: no cover - Windows only
    job = job_mod.Job(kill_on_close=True, die_on_unhandled=True, breakaway_ok=False)
    try:
        return ac.run_contained([runtime_py, "-I", "-X", "utf8", "-u", os.path.join(run_dir, CHILD),
                                 broker.spec_argument(spec)],
                                cwd=run_dir, env=ac.contained_env(run_dir), sid=sid, job=job,
                                timeout_s=CHILD_TIMEOUT_S, lpac=lpac)
    finally:
        job.close()


def _cleanup(targets, name, log):  # pragma: no cover - Windows only
    removed = []
    for label, folder in targets.items():
        if folder:
            path = os.path.join(folder, name)
            if os.path.exists(path):
                try:
                    os.remove(path)
                    removed.append(label)
                except OSError as exc:
                    log.line(f"could not remove {label}'s file: {exc}")
    return removed


def body(spike, args, log):  # pragma: no cover - Windows only
    if not win32.IS_WINDOWS:
        raise RuntimeError("S5 measures Windows AppContainers; run it on Windows")

    try:
        sid, how = ac.create_profile()
    except OSError as exc:
        spike.check("appcontainer_profile", "created or reused by a standard user", f"failed: {exc}", False)
        return
    spike.check("appcontainer_profile", "created or reused by a standard user", how, True, f"package SID {sid}")
    user_sid = win32.current_user_sid()
    engine = run_pipes = gate = blob_file = None
    targets, write_name, mutex = {}, f"eb-spike-s5-{secrets.token_hex(6)}.txt", None
    try:
        runtime_py, detail = ac.prepare_runtime(args.work, sid, log)
        spike.info("runtime", detail)
        run_dir = ac.new_run_dir(args.work, "s5", sid)
        broker.copy_probe(CHILD, run_dir)
        engine = broker.EngineStandIn()
        blob, digest, dpapi_problem = _dpapi_blob()
        if dpapi_problem:
            spike.info("dpapi_blob", dpapi_problem,
                       expected="recorded (no blob of this user: dpapi_unprotect_user_blob is unproven)")
        blob_before = (False, "no DPAPI blob of this user")
        if blob:
            try:
                blob_file, blob_before = write_blob_file(os.path.join(ac.local_appdata_folder(), BLOB_FOLDER), blob)
            except OSError as exc:
                blob_before = (False, f"no LocalAppData: {type(exc).__name__}")
            if not blob_before[0]:
                log.line(f"DPAPI blob file not proven: {blob_before[1]}")
        broker_object = f"eb-spike-broker-{secrets.token_hex(6)}"
        mutex = win32.api().CreateMutexW(None, False, "Local\\" + broker_object)
        control_global = win32.api().CreateMutexW(None, False, f"Global\\eb-spike-control-{secrets.token_hex(6)}")
        spike.info("broker_creates_global_object", "created" if control_global else f"denied {win32.last_error()}",
                   expected="recorded (the control: this user outside the container)")
        if control_global:
            win32.api().CloseHandle(control_global)
        run_name = pipes.unique_name("eb-spike-run")
        run_pipes = broker.RunPipes({"global_name": (pipes.global_path(run_name), pipes.global_path(run_name),
                                                     pipes.data_pipe_sddl(user_sid, sid))}, 60.0)
        targets = _write_targets(args.work, run_dir, os.path.dirname(runtime_py))
        spec = {"broker_pid": os.getpid(), "engine_pid": engine.pid,
                "rights": {**matrix.CONTROL_RIGHTS, **matrix.RECORDED_RIGHTS},
                "write_targets": targets, "write_name": write_name, "run_dir": run_dir,
                "object_name": f"eb-spike-s5-{secrets.token_hex(6)}", "broker_object": broker_object,
                "run_pipe_name": run_name, "dpapi_blob": blob, "dpapi_sha256": digest,
                "dpapi_file": blob_file or ""}

        for name, value in uac_facts().items():
            spike.info(UAC_VALUES[name], str(value), expected=f"recorded (fact: {name}, what a runas meets)")
        runas_control = None
        if child.session_id() == 0:              # session 0 only: on a desktop it would prompt a person
            runas_control = child.runas_facts()
            spike.info("runas_control_outside_container", broker.short(runas_control),
                       expected="recorded (session 0: the broker's own runas outside the container tells a missing "
                                "desktop from a prompt)")
        # Session 0's service window station refuses user32 to the container (run 48890633999): the gate
        # records it and, on GitHub, grants and undoes in the finally below.
        gate = winsta.user32_gate(spike, args.context, lambda: _ctypes_control(runtime_py, run_dir, sid))
        res = _run_child(runtime_py, run_dir, spec, sid)
        lines = broker.probe_lines(res.out)
        spike.check("child_started", "the probe starts in the AppContainer and its job",
                    "started" if "hello" in lines else f"did not start: {broker.describe_run(res)}", "hello" in lines)
        spike.metric("child", {"seconds": round(res.seconds, 2), "timed_out": res.timed_out, "rc": res.rc})
        # The broker is this process; the engine stand-in must still run, or its pid may be another's.
        alive = {"open_broker_process": True, "open_engine_process": engine.alive()}
        record_attempts(spike, mark_user32_unproven(judge_s5(lines, alive=alive, runas_control=runas_control,
                                                             package_sid=sid), gate.unproven), args.context)
        spike.info("create_global_object_placement", placement_summary(lines.get("create_global_object")),
                   detail=broker.short({k: (lines.get("create_global_object") or {}).get(k)
                                        for k in ("paths", "already_existed", "token")}, 3900),
                   expected="recorded (for the owner's decision D2: where each Global\\ name landed — "
                            "\\BaseNamedObjects is the global namespace —, whether it already existed, the "
                            "session and the token's SeCreateGlobalPrivilege)")
        blob_after = prove_blob_file(blob_file, bytes.fromhex(blob)) if blob_file else blob_before
        dpapi_line = lines.get("dpapi_unprotect_user_blob") or {}
        ok, observed = judge_blob_unreadable(blob_before, blob_after, dpapi_line.get("blob_file"))
        spike.check("dpapi_blob_unreadable", BLOB_UNREADABLE_EXPECTED, observed, ok,
                    broker.short({"before": blob_before, "after": blob_after, "child": dpapi_line.get("blob_file")},
                                 3900))
        spike.info("removed_after_the_attempts", ",".join(_cleanup(targets, write_name, log)) or "nothing",
                   expected="recorded (anything an attempt created outside the run directory, deleted)")

        spec_lpac = lpac_spec(spec)
        res2 = _run_child(runtime_py, run_dir, spec_lpac, sid, lpac=True)
        lpac_lines = broker.probe_lines(res2.out)
        if "hello" not in lpac_lines:
            spike.info("lpac_started", winsta.station_note(gate, f"did not start: {broker.describe_run(res2)}"),
                       expected="recorded (spec C, C6-03: an LPAC comparison)")
        alive = {"open_broker_process": True, "open_engine_process": engine.alive()}
        lpac_rows = (judge_s5(lpac_lines, alive=alive, runas_control=runas_control, package_sid=sid)
                     if "hello" in lpac_lines else ())
        for name, _kind, outcome, observed in lpac_rows:
            spike.info(f"lpac_{name}", winsta.station_note(gate, observed),
                       expected="recorded (spec C, C6-03: an LPAC comparison)")
        _cleanup(targets, spec_lpac["write_name"], log)
    finally:
        if gate is not None:
            gate.close(spike)
        _remove_blob_file(blob_file, log)
        if mutex:
            win32.api().CloseHandle(mutex)
        for thing in (run_pipes, engine):
            if thing is not None:
                thing.close()
        spike.info("profile_deleted", ac.delete_profile(), expected="recorded (cleanup)")
        shutil.rmtree(os.path.join(ac.sandbox_dir(args.work), "runs", "s5"), ignore_errors=True)


def main(argv=None):
    return sc.run_spike(SPIKE, __doc__.splitlines()[0], body, argv)


if __name__ == "__main__":
    sys.exit(main())
