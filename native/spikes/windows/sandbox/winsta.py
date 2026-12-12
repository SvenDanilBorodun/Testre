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
and desktop names, whether the station is interactive, both DACLs and the rights the package SIDs already
hold there (``package_aces``: a school PC's ``WinSta0\\Default`` is the comparison); on a non-interactive
station on GitHub it makes one control start (expected to fail), grants ALL APPLICATION PACKAGES and ALL
RESTRICTED APPLICATION PACKAGES the read, atom and window rights of ``STATION_RIGHTS`` and ``DESKTOP_RIGHTS``
(never DELETE, WRITE_DAC or WRITE_OWNER), makes the control start again and judges
``user32_available``; ``Gate.close`` undoes the grant, so a later launch on this station meets the DACL it
had, and judges ``window_station_restored``. On a school PC it only records — the person's own window
station is never changed. A grant that is refused makes every check that needs ``user32`` "unproven on
GitHub (session 0)" (``check``; ``matrix.without_user32``) and ``user32_available`` a failure, so a spike
whose user32 checks judged nothing never passes. Spike code, never the product's rules.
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
DELETE = 0x00010000
READ_CONTROL = 0x00020000
WRITE_DAC = 0x00040000
WRITE_OWNER = 0x00080000
SDDL_REVISION_1 = 1

# The rights the grant gives each package SID, from Microsoft Learn's "Window Station Security and Access
# Rights" and "Desktop Security and Access Rights". A process connects to its station and desktop when it
# first calls a USER32 function ("Process Connection to a Window Station", opened for MAXIMUM_ALLOWED); no
# documented minimum exists, so the grant is chosen as what such a process reads and uses there, and
# ``user32_available`` says whether it was enough. Station: enumerate and read it, its desktops and global atoms
# (GENERIC_READ and GENERIC_EXECUTE of a noninteractive station, less WINSTA_EXITWINDOWS). Desktop: read and
# write its objects, create windows and menus (GENERIC_READ and the window rights of GENERIC_WRITE, less
# hooks, journal record and playback and SwitchDesktop). READ_CONTROL on both; never DELETE, WRITE_DAC or
# WRITE_OWNER, and nothing inheritable.
WINSTA_ENUMDESKTOPS, WINSTA_READATTRIBUTES, WINSTA_ACCESSGLOBALATOMS, WINSTA_ENUMERATE = 0x0001, 0x0002, 0x0020, 0x0100
DESKTOP_READOBJECTS, DESKTOP_CREATEWINDOW, DESKTOP_CREATEMENU = 0x0001, 0x0002, 0x0004
DESKTOP_ENUMERATE, DESKTOP_WRITEOBJECTS = 0x0040, 0x0080
STATION_RIGHTS = (WINSTA_ENUMDESKTOPS | WINSTA_READATTRIBUTES | WINSTA_ACCESSGLOBALATOMS | WINSTA_ENUMERATE
                  | READ_CONTROL)
DESKTOP_RIGHTS = (DESKTOP_READOBJECTS | DESKTOP_CREATEWINDOW | DESKTOP_CREATEMENU | DESKTOP_ENUMERATE
                  | DESKTOP_WRITEOBJECTS | READ_CONTROL)
GRANT_RIGHTS = {"station": STATION_RIGHTS, "desktop": DESKTOP_RIGHTS}
# DELETE, WRITE_DAC, WRITE_OWNER, ACCESS_SYSTEM_SECURITY, MAXIMUM_ALLOWED and GENERIC_ALL (which maps to
# all three standard rights).
NEVER_GRANTED = DELETE | WRITE_DAC | WRITE_OWNER | 0x01000000 | 0x02000000 | 0x10000000

UNPROVEN_NOTE = "unproven on GitHub (session 0)"
# A row measured on GitHub's station after the grant: the grant gives ALL RESTRICTED APPLICATION PACKAGES
# (an LPAC) rights a school PC's WinSta0 may not, so such a row does not say what a school PC answers.
GRANTED_NOTE = "on a granted station"
USER32_AVAILABLE_EXPECTED = ("user32 initialises in the AppContainer on this window station (GitHub: the control "
                             "start succeeds, before the grant or after it); otherwise the checks that need user32 "
                             "judged nothing")
RESTORED_EXPECTED = "the grant undone: the station and the desktop have the DACL they had before the run"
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


# SDDL's two-letter rights (Microsoft Learn, "ACE Strings"): Windows writes a mask it can spell this way in
# letters, so a grant read back as SDDL may read "CCDCWPCRRC" for 0x20123.
_SDDL_RIGHTS = {"GA": 0x10000000, "GR": 0x80000000, "GW": 0x40000000, "GX": 0x20000000, "RC": 0x00020000,
                "SD": 0x00010000, "WD": 0x00040000, "WO": 0x00080000, "CC": 0x1, "DC": 0x2, "LC": 0x4, "SW": 0x8,
                "RP": 0x10, "WP": 0x20, "DT": 0x40, "LO": 0x80, "CR": 0x100, "FA": 0x1F01FF, "FR": 0x120089,
                "FW": 0x120116, "FX": 0x1200A0, "KA": 0xF003F, "KR": 0x20019, "KW": 0x20006, "KX": 0x20019}


def rights_mask(text):
    """The access mask of an ACE's rights field (``0x…`` or SDDL letters), or None when unreadable. Pure."""
    text = (text or "").strip()
    if text.lower().startswith("0x"):
        try:
            return int(text, 16)
        except ValueError:
            return None
    if not text or len(text) % 2:
        return None
    mask = 0
    for i in range(0, len(text), 2):
        bit = _SDDL_RIGHTS.get(text[i:i + 2].upper())
        if bit is None:
            return None
        mask |= bit
    return mask


def package_aces(sddl, sids=GRANTED_SIDS):
    """{sid: [the rights of each allow ACE of ``sid`` (``flags:rights`` when it has flags; letters followed by
    their mask)]} for each SID of ``sids`` (an SDDL alias counted as its SID). Pure."""
    out = {sid: [] for sid in sids}
    for ace in aces(sddl):
        parts = ace.split(";")
        if len(parts) == 6 and parts[0].upper() == "A" and _sid(parts[5]) in out:
            mask = rights_mask(parts[2])
            rights = parts[2] if mask is None or parts[2].lower().startswith("0x") else f"{parts[2]}={mask:#x}"
            out[_sid(parts[5])].append(f"{parts[1]}:{rights}" if parts[1] else rights)
    return out


def with_package_grant(sddl, rights, to_sids=GRANTED_SIDS):
    """``sddl`` with one allow ACE of exactly ``rights`` (no flags: nothing inheritable) for each SID of
    ``to_sids``, appended at the end of the DACL (after every deny ACE). A SID that already holds an allow
    ACE without flags covering ``rights`` (in hex or SDDL letters, also as its SDDL alias) gets none.
    Refuses a right of ``NEVER_GRANTED``. Pure."""
    if rights & NEVER_GRANTED:
        raise ValueError(f"the grant never gives DELETE, WRITE_DAC, WRITE_OWNER or GENERIC_ALL ({rights:#x})")
    covered = set()
    for ace in aces(sddl):
        parts = ace.split(";")
        if len(parts) == 6 and parts[0].upper() == "A" and not parts[1]:
            mask = rights_mask(parts[2])
            if mask is not None and mask & rights == rights:
                covered.add(_sid(parts[5]))
    new = [f"(A;;{rights:#x};;;{sid})" for sid in to_sids if _sid(sid) not in covered]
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


def package_rights_summary(facts):
    """The recorded line of ``window_station_package_rights`` (pure): the allow ACEs ALL APPLICATION PACKAGES
    and ALL RESTRICTED APPLICATION PACKAGES hold on the station and the desktop before anything is granted
    (a school PC's ``WinSta0\\Default`` against GitHub's granted station)."""
    names = {ALL_APPLICATION_PACKAGES: "ALL APPLICATION PACKAGES", ALL_RESTRICTED_APPLICATION_PACKAGES:
             "ALL RESTRICTED APPLICATION PACKAGES"}
    parts = []
    for kind in ("station", "desktop"):
        sddl = facts.get(f"{kind}_dacl") or ""
        if not sddl.startswith("D:"):
            parts.append(f"{kind}: DACL not read")
            continue
        held = package_aces(sddl)
        parts.append(f"{kind}: " + ", ".join(f"{names[sid]} {' '.join(held[sid]) or 'none'}" for sid in GRANTED_SIDS))
    return "; ".join(parts)


def station_note(gate, observed):
    """``observed`` marked ``GRANTED_NOTE`` when it was measured on GitHub's station after the grant (the
    LPAC rows). Pure."""
    return f"{GRANTED_NOTE}: {observed}" if gate is not None and gate.state == GRANTED else observed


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
        """Undo the grant and judge ``window_station_restored`` (a failed restore fails the spike); idempotent.
        Never raises: the caller's ``finally`` still deletes the profile."""
        grant, self.grant = self.grant, None
        if grant is None:
            return
        try:
            ok, detail = grant.undo()
        except Exception as exc:  # noqa: BLE001 - a restore that raised is a failed restore, recorded
            ok, detail = False, f"undo raised {type(exc).__name__}: {exc}"
        spike.check("window_station_restored", RESTORED_EXPECTED, detail[:380], bool(ok))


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
    spike.info("window_station_package_rights", package_rights_summary(found)[:380],
               expected="recorded (the package SIDs' own rights on the station and the desktop, before any grant)")
    if not needs_grant(found, context):
        return Gate(INTERACTIVE if found.get("interactive") else RECORD_ONLY, found)
    started, text = control()
    spike.info("user32_control_before_grant", text[:380],
               expected="recorded (a process that loads user32 on session 0's service station: 0xC0000142 or "
                        "'DLL initialization routine failed' expected)")
    if started:
        spike.check("user32_available", USER32_AVAILABLE_EXPECTED, "started before any grant", True)
        return Gate(NOT_NEEDED, found)
    grant = make_grant(found)
    try:
        granted, detail = grant.apply()
    except BaseException:
        if getattr(grant, "applied", None):        # apply's own undo left a part granted
            Gate(REFUSED, found, grant).close(spike)
        raise
    spike.info("window_station_grant", detail[:380],
               expected=f"recorded (ALL APPLICATION PACKAGES and ALL RESTRICTED APPLICATION PACKAGES get "
                        f"{STATION_RIGHTS:#x} on the station and {DESKTOP_RIGHTS:#x} on the desktop)")
    if not granted:
        spike.check("user32_available", USER32_AVAILABLE_EXPECTED,
                    f"the grant was refused, the checks that need user32 judged nothing: {detail}"[:380], False)
        return Gate(REFUSED, found, grant if getattr(grant, "applied", None) else None)
    gate = Gate(GRANTED, found, grant)             # holds the grant before anything else can fail
    try:
        started, text = control()
    except BaseException:
        gate.close(spike)
        raise
    spike.info("user32_control_after_grant", text[:380], expected="recorded (the same start after the grant)")
    spike.check("user32_available", USER32_AVAILABLE_EXPECTED,
                "started after the grant" if started else f"did not start after the grant: {text}"[:380], bool(started))
    return gate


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

    def apply(self):
        """(ok, detail). A part that failed is undone: either both objects carry the grant or neither; an
        exception (any, ``KeyboardInterrupt`` too) undoes whatever part was applied and goes on. A part whose
        undo failed stays in ``applied`` for ``Gate.close``."""
        try:
            return self._apply()
        except BaseException:
            self.undo()
            raise

    def _apply(self):
        done = []
        for kind in ("station", "desktop"):
            original = self.facts.get(f"{kind}_dacl") or ""
            if not original.startswith("D:"):
                return self._refused(f"the {kind}'s DACL could not be read ({original[:200]})")
            granted = with_package_grant(original, GRANT_RIGHTS[kind])
            if granted == original:
                done.append(f"{kind} {self.facts.get(kind)} already granted")
                continue
            self.applied[kind] = original              # recorded before the write: an interrupted write is undone
            err = self._write(kind, granted)
            if err:
                del self.applied[kind]                 # SetSecurityInfo failed: that object kept its DACL
                return self._refused(f"SetSecurityInfo on the {kind} answered Win32 error {err}")
            done.append(f"{kind} {self.facts.get(kind)} {GRANT_RIGHTS[kind]:#x}")
        return True, "granted: " + "; ".join(done)

    def _refused(self, why):
        if not self.applied:
            return False, f"refused: {why}"
        _ok, undone = self.undo()
        return False, f"refused: {why}; {undone}"

    def undo(self):
        """(ok, detail): every object the grant changed gets the DACL it had. One object's failure (an error or
        an exception) never stops the other's restore; what was not restored stays in ``applied``."""
        out = []
        for kind, original in list(self.applied.items()):
            try:
                err = self._write(kind, original)
            except Exception as exc:  # noqa: BLE001 - recorded, and the other object is still restored
                out.append(f"{kind} not restored (raised {type(exc).__name__}: {exc})")
                continue
            out.append(f"{kind} {'restored' if not err else f'not restored (Win32 error {err})'}")
            if not err:
                del self.applied[kind]
        return not self.applied, "; ".join(out) or "nothing to restore"
