# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The window station and desktop a contained process starts on (spec B, B05).

Sandbox run 48890633999: on GitHub every spike runs as a password-logon scheduled task, so in session 0 on
a non-interactive service window station. There every contained process that loads ``user32.dll`` failed
to initialise — ``java`` and ``javac`` exited 0xC0000142 (STATUS_DLL_INIT_FAILED), ``import ctypes``
failed with "A dynamic link library (DLL) initialization routine failed" — while ``python.exe`` itself,
which loads no ``user32``, started. ``user32`` initialises only where the container may use its window
station and desktop; a normal logon session's ``WinSta0\\Default`` already admits AppContainers, a service
window station's DACL names the logon SID only.

``user32_gate`` is the one flow the spikes S1, S2, S5 and S-J share: it records the session, the station
and desktop names, whether the station is interactive and both DACLs; on a non-interactive station on
GitHub it makes one control start (expected to fail), grants ALL APPLICATION PACKAGES and ALL RESTRICTED
APPLICATION PACKAGES exactly the logon SID's rights on both objects, and makes the control start again;
``Gate.close`` undoes the grant (a later launch on this station meets the DACL it had; a leftover grant
broke later launches elsewhere). On a school PC it only records — the person's own window station is never
changed. A grant that is refused makes every check that needs ``user32`` "unproven on GitHub (session 0)"
(``check``; ``matrix.without_user32``), never a pass. Spike code, never the product's rules.
"""

from __future__ import annotations

import ctypes
import json
import re

import eb_spike_sandbox

win32 = eb_spike_sandbox.load("win32")

ALL_APPLICATION_PACKAGES = "S-1-15-2-1"
ALL_RESTRICTED_APPLICATION_PACKAGES = "S-1-15-2-2"
GRANTED_SIDS = (ALL_APPLICATION_PACKAGES, ALL_RESTRICTED_APPLICATION_PACKAGES)
# The SDDL aliases ConvertSecurityDescriptorToStringSecurityDescriptorW writes for these SIDs.
SDDL_ALIASES = {"AC": ALL_APPLICATION_PACKAGES}

UOI_FLAGS = 1
UOI_NAME = 2
WSF_VISIBLE = 0x0001
SE_WINDOW_OBJECT = 7
DACL_SECURITY_INFORMATION = 0x00000004
READ_CONTROL = 0x00020000
WRITE_DAC = 0x00040000
SDDL_REVISION_1 = 1

UNPROVEN_NOTE = "unproven on GitHub (session 0)"
# Gate states: nothing to do on an interactive station; a school PC records only; the control started
# before any grant; the grant was applied; the grant was refused (user32 checks unproven); the station
# could not be read.
INTERACTIVE, RECORD_ONLY, NOT_NEEDED, GRANTED, REFUSED, UNKNOWN = (
    "interactive", "record_only", "not_needed", "granted", "refused", "unknown")

_ACE = re.compile(r"\(([^()]*)\)")


# ---------------------------------------------------------------------------------------------
# The DACL as SDDL (pure)
# ---------------------------------------------------------------------------------------------

def _sid(text):
    text = text.strip()
    return SDDL_ALIASES.get(text.upper(), text).upper()


def aces(sddl):
    """The ACE strings of an SDDL's DACL, in order (``type;flags;rights;guid;guid;sid``)."""
    dacl = _dacl_part(sddl)
    return [m.group(1) for m in _ACE.finditer(dacl)]


def _dacl_part(sddl):
    start = sddl.find("D:")
    if start < 0:
        return ""
    end = sddl.find("S:", start)
    return sddl[start:] if end < 0 else sddl[start:end]


def logon_aces(sddl, logon_sid):
    """The allow ACEs of ``logon_sid`` (the rights a grant copies)."""
    out = []
    for ace in aces(sddl):
        parts = ace.split(";")
        if len(parts) == 6 and parts[0].upper() == "A" and _sid(parts[5]) == _sid(logon_sid):
            out.append(parts)
    return out


def grant_like(sddl, logon_sid, to_sids=GRANTED_SIDS):
    """``sddl`` with every allow ACE of ``logon_sid`` copied, flags and rights unchanged, for each SID of
    ``to_sids``, appended at the end of the DACL (after every deny ACE). An ACE already there (also as its
    SDDL alias) is not added twice. Pure."""
    present = {tuple(p[:5]) + (_sid(p[5]),) for p in (a.split(";") for a in aces(sddl)) if len(p) == 6}
    new = []
    for parts in logon_aces(sddl, logon_sid):
        for sid in to_sids:
            key = tuple(parts[:5]) + (_sid(sid),)
            if key not in present:
                present.add(key)
                new.append("(" + ";".join(parts[:5] + [sid]) + ")")
    if not new:
        return sddl
    start = sddl.find("D:")
    end = sddl.find("S:", start)
    end = len(sddl) if end < 0 else end
    return sddl[:end] + "".join(new) + sddl[end:]


def needs_grant(facts, context):
    """A non-interactive station on GitHub (session 0's service station); a school PC is never changed."""
    return context == "github" and isinstance(facts, dict) and facts.get("interactive") is False


def summary(facts):
    """The recorded line of ``window_station`` (pure)."""
    interactive = {True: "interactive", False: "not interactive"}.get(facts.get("interactive"), "unknown")
    return (f"session {facts.get('session')}, station {facts.get('station')} ({interactive}), "
            f"desktop {facts.get('desktop')}, logon SID {facts.get('logon_sid')}")


# ---------------------------------------------------------------------------------------------
# The gate
# ---------------------------------------------------------------------------------------------

class Gate:
    """What ``user32_gate`` decided: ``state``, the facts read, the grant to undo."""

    def __init__(self, state, facts=None, grant=None):
        self.state, self.facts, self.grant = state, facts, grant

    @property
    def unproven(self):
        """The checks that need user32 judge nothing: the grant they needed was refused."""
        return self.state == REFUSED

    def close(self, spike):
        """Undo the grant (recorded); idempotent."""
        if self.grant is None:
            return
        ok, detail = self.grant.undo()
        spike.info("window_station_restored", detail,
                   expected="recorded (the grant undone: a later launch on this station meets the DACL it had)")
        self.grant = None


def user32_gate(spike, context, control, *, read_facts=None, make_grant=None):
    """Record the window station and desktop; on a non-interactive station on GitHub make ``control()``
    (``(started, text)``) once, grant, and make it again. Returns the ``Gate``."""
    read_facts = read_facts or facts
    make_grant = make_grant or Grant
    try:
        found = read_facts()
    except OSError as exc:
        spike.info("window_station", f"unreadable: {exc}"[:380],
                   expected="recorded (session, station, desktop, whether interactive, both DACLs)")
        return Gate(UNKNOWN)
    spike.info("window_station", summary(found),
               detail=json.dumps({k: found.get(k) for k in ("station_dacl", "desktop_dacl")}, ensure_ascii=False),
               expected="recorded (session, station, desktop, whether interactive, both DACLs)")
    spike.metric("window_station", found)
    if not needs_grant(found, context):
        return Gate(INTERACTIVE if found.get("interactive") else RECORD_ONLY, found)
    started, text = control()
    spike.info("user32_control_before_grant", text[:380],
               expected="recorded (a process that loads user32 on session 0's service station: 0xC0000142 or "
                        "'DLL initialization routine failed' expected)")
    if started:
        return Gate(NOT_NEEDED, found)
    grant = make_grant(found)
    granted, detail = grant.apply()
    spike.info("window_station_grant", detail[:380],
               expected="recorded (ALL APPLICATION PACKAGES and ALL RESTRICTED APPLICATION PACKAGES get the logon "
                        "SID's rights on the station and the desktop)")
    if not granted:
        return Gate(REFUSED, found)
    started, text = control()
    spike.info("user32_control_after_grant", text[:380], expected="recorded (the same start after the grant)")
    return Gate(GRANTED, found, grant)


def check(spike, gate, name, expected, observed, ok, detail=""):
    """A check that needs user32: while ``gate.unproven`` anything but a pass is recorded unproven (ok None),
    never a pass and never a failure of the sandbox."""
    if gate is not None and gate.unproven and ok is not True:
        return spike.check(name, expected, f"{UNPROVEN_NOTE}: {observed}", None, detail)
    return spike.check(name, expected, observed, ok, detail)


# ---------------------------------------------------------------------------------------------
# Windows
# ---------------------------------------------------------------------------------------------

def _object_name(handle):  # pragma: no cover - Windows only
    w = win32.api()
    need = win32.DWORD(0)
    buf = ctypes.create_unicode_buffer(256)
    if not w.GetUserObjectInformationW(handle, UOI_NAME, buf, ctypes.sizeof(buf), ctypes.byref(need)):
        if need.value <= ctypes.sizeof(buf):
            raise OSError(f"GetUserObjectInformationW(UOI_NAME) error {win32.last_error()}")
        buf = ctypes.create_unicode_buffer(need.value // ctypes.sizeof(ctypes.c_wchar) + 1)
        win32.check(w.GetUserObjectInformationW(handle, UOI_NAME, buf, ctypes.sizeof(buf), ctypes.byref(need)),
                    "GetUserObjectInformationW(UOI_NAME)")
    return buf.value


def _visible(handle):  # pragma: no cover - Windows only
    flags = win32.USEROBJECTFLAGS()
    need = win32.DWORD(0)
    win32.check(win32.api().GetUserObjectInformationW(handle, UOI_FLAGS, ctypes.byref(flags), ctypes.sizeof(flags),
                                                      ctypes.byref(need)), "GetUserObjectInformationW(UOI_FLAGS)")
    return bool(flags.dwFlags & WSF_VISIBLE)


def read_dacl(handle):  # pragma: no cover - Windows only
    """The DACL of a window station or desktop as SDDL, or the error text."""
    w = win32.api()
    sd = win32.PVOID()
    err = w.GetSecurityInfo(handle, SE_WINDOW_OBJECT, DACL_SECURITY_INFORMATION, None, None, None, None,
                            ctypes.byref(sd))
    if err:
        return f"GetSecurityInfo error {err}"
    try:
        text = ctypes.c_void_p()
        if not w.ConvertSecurityDescriptorToStringSecurityDescriptorW(sd, SDDL_REVISION_1, DACL_SECURITY_INFORMATION,
                                                                      ctypes.byref(text), None):
            return f"ConvertSecurityDescriptorToStringSecurityDescriptorW error {win32.last_error()}"
        return win32.wide_string_at(text)
    finally:
        win32.free_local(sd)


def write_dacl(handle, sddl):  # pragma: no cover - Windows only
    """Set the DACL of a window station or desktop from SDDL; 0 or the Win32 error."""
    w = win32.api()
    sd = win32.PVOID()
    if not w.ConvertStringSecurityDescriptorToSecurityDescriptorW(sddl, SDDL_REVISION_1, ctypes.byref(sd), None):
        return win32.last_error()
    try:
        present, defaulted, dacl = win32.BOOL(0), win32.BOOL(0), win32.PVOID()
        if not w.GetSecurityDescriptorDacl(sd, ctypes.byref(present), ctypes.byref(dacl), ctypes.byref(defaulted)):
            return win32.last_error()
        return w.SetSecurityInfo(handle, SE_WINDOW_OBJECT, DACL_SECURITY_INFORMATION, None, None, dacl, None)
    finally:
        win32.free_local(sd)


def _handles():  # pragma: no cover - Windows only
    w = win32.api()
    return {"station": w.GetProcessWindowStation(), "desktop": w.GetThreadDesktop(w.GetCurrentThreadId())}


def facts():  # pragma: no cover - Windows only
    """The session, the station and desktop names, whether the station is interactive (WSF_VISIBLE), the
    token's logon SID and both DACLs."""
    if not win32.IS_WINDOWS:
        raise OSError("window stations exist on Windows only")
    handles = _handles()
    return {"session": win32.session_id(), "station": _object_name(handles["station"]),
            "desktop": _object_name(handles["desktop"]), "interactive": _visible(handles["station"]),
            "logon_sid": win32.logon_sid(), "station_dacl": read_dacl(handles["station"]),
            "desktop_dacl": read_dacl(handles["desktop"])}


class Grant:
    """The session-0 grant on this process's own window station and desktop, and its undo."""

    def __init__(self, found):
        self.facts = found
        self.applied = {}                         # object -> the SDDL it had before

    def _open(self, kind):  # pragma: no cover - Windows only
        """(handle, close) for READ_CONTROL | WRITE_DAC: reopened by name, else this process's own handle."""
        w = win32.api()
        name = self.facts.get(kind)
        if kind == "station":
            h = w.OpenWindowStationW(name, False, READ_CONTROL | WRITE_DAC)
            if h:
                return h, w.CloseWindowStation
        else:
            h = w.OpenDesktopW(name, 0, False, READ_CONTROL | WRITE_DAC)
            if h:
                return h, w.CloseDesktop
        return _handles()[kind], None

    def _write(self, kind, sddl):  # pragma: no cover - Windows only
        handle, close = self._open(kind)
        try:
            return write_dacl(handle, sddl)
        finally:
            if close is not None:
                close(handle)

    def apply(self):  # pragma: no cover - Windows only
        """(ok, detail). A part that failed is undone: either both objects carry the grant or neither."""
        logon = self.facts.get("logon_sid")
        if not logon:
            return False, "refused: the token has no logon SID"
        for kind in ("station", "desktop"):
            original = self.facts.get(f"{kind}_dacl") or ""
            if not original.startswith("D:"):
                self.undo()
                return False, f"refused: the {kind}'s DACL could not be read ({original[:200]})"
            if not logon_aces(original, logon):
                self.undo()
                return False, f"refused: the logon SID has no allow ACE on the {kind}"
            err = self._write(kind, grant_like(original, logon))
            if err:
                self.undo()
                return False, f"refused: SetSecurityInfo on the {kind} answered Win32 error {err}"
            self.applied[kind] = original
        return True, f"granted on station {self.facts.get('station')} and desktop {self.facts.get('desktop')}"

    def undo(self):  # pragma: no cover - Windows only
        """(ok, detail): every object the grant changed gets the DACL it had."""
        out = []
        for kind, original in list(self.applied.items()):
            err = self._write(kind, original)
            out.append(f"{kind} {'restored' if not err else f'not restored (Win32 error {err})'}")
            if not err:
                del self.applied[kind]
        return not self.applied, "; ".join(out) or "nothing to restore"
