# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What two accounts of one Windows PC can do to each other's calibration (spec C, C4-08a, owner R17; Appendix 4 B6).

``native/ci/prepare_windows_leg.ps1`` runs it as the leg's administrator, before there is a stage, with whatever Python the
runner has (3.9 or newer, the standard library only):

    python -I -X utf8 kit_acl_probe.py <a folder of %ProgramData% that is not there>

The first six lines of stdin are account A's name, SID and password and account B's. The kit root is made by the product's
own ``apply_installer_acl``, each folder by its ``ensure_own_folder``; every action is then tried as that user, by
impersonation on this thread, and written down as ``done`` or ``denied``. ``test_kit_acl_two_accounts.py`` reads the JSON
that goes to stdout and says what has to stand there.
"""

import contextlib
import json
import os
from pathlib import Path
import shutil
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "engine"))
from edubotics_proc import kit_calib  # noqa: E402

LOGONS = (3, 2, 4)                       # LOGON32_LOGON_NETWORK, _INTERACTIVE, _BATCH: the first the PC grants
USERS_MODIFY = "(A;OICI;0x1301bf;;;BU)"


@contextlib.contextmanager
def as_user(name, password):
    """This thread acts as a local account."""
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    advapi32.LogonUserW.restype = advapi32.ImpersonateLoggedOnUser.restype = advapi32.RevertToSelf.restype = wintypes.BOOL
    advapi32.LogonUserW.argtypes = (wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                                    ctypes.POINTER(wintypes.HANDLE))
    advapi32.ImpersonateLoggedOnUser.argtypes = (wintypes.HANDLE,)
    advapi32.RevertToSelf.argtypes = ()
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    token = wintypes.HANDLE()
    if not any(advapi32.LogonUserW(name, ".", password, kind, 0, ctypes.byref(token)) for kind in LOGONS):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        if not advapi32.ImpersonateLoggedOnUser(token):
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            yield
        finally:
            if not advapi32.RevertToSelf():
                os._exit(3)              # as somebody else nothing here may go on
    finally:
        kernel32.CloseHandle(token)


def probe(parent, a, b):
    """``a`` and ``b``: ``(name, sid, password)``."""
    parent, results, notes = Path(parent), {}, {}
    kit = parent / "kit"
    calib = kit / "calib"

    def tried(name, action, *arguments):
        try:
            notes[name] = action(*arguments)
            results[name] = "done"
        except PermissionError:
            results[name] = "denied"
        except OSError as error:
            results[name] = "failed: {} {}".format(type(error).__name__, getattr(error, "winerror", None) or error.errno)

    def write(path, text="x"):
        with open(path, "w") as file:
            file.write(text)

    def read(path):
        with open(path) as file:
            return file.read()

    # a user was first: the folder above the kit is there and is B's
    with as_user(b[0], b[2]):
        kit.mkdir(parents=True)
        write(kit / "forged")
    notes["squatted owner"] = kit_calib.SYSTEM.facts(parent).owner
    kit_calib.apply_installer_acl(kit)
    notes["owners"] = [kit_calib.SYSTEM.facts(path).owner for path in (parent, kit, calib)]
    notes["forged is gone"] = not (kit / "forged").exists()
    kit_calib.apply_installer_acl(kit)                                       # an update runs it again

    with as_user(a[0], a[2]):
        own_a = kit_calib.ensure_own_folder(kit, a[1], True)
        (own_a / "calibration").mkdir()
        write(own_a / "calibration" / "arm_check.json", "A's")
        tried("A writes kit.json", write, kit / "kit.json", "{}")
        tried("A writes owner.lock", write, kit / "owner.lock")
        notes["A judges its folder"] = kit_calib.folder_verdict(own_a)
    check = own_a / "calibration" / "arm_check.json"
    with as_user(b[0], b[2]):
        tried("B reads A's arm check", read, check)
        tried("B makes a file in A's folder", write, own_a / "x")
        tried("B makes a file beside A's arm check", write, own_a / "calibration" / "x")
        tried("B overwrites A's arm check", write, check)
        tried("B renames A's arm check", os.rename, check, own_a / "calibration" / "y")
        tried("B deletes A's arm check", os.unlink, check)
        tried("B renames A's folder", os.rename, own_a, calib / "z")
        tried("B deletes A's folder", shutil.rmtree, own_a)
        tried("B opens A's folder to everybody", kit_calib.SYSTEM.set_security, own_a, "D:P" + USERS_MODIFY)
        tried("B takes A's folder", kit_calib.SYSTEM.set_security, own_a, "O:" + b[1] + "D:P" + USERS_MODIFY)
        tried("B makes a file in calib", write, calib / "x")
        tried("B makes a folder in the kit", os.mkdir, kit / "x")
        tried("B renames calib", os.rename, calib, kit / "z")
        tried("B renames the kit", os.rename, kit, parent / "z")
        tried("B renames the folder above the kit", os.rename, parent, str(parent) + "-z")
        tried("B opens the kit to everybody", kit_calib.SYSTEM.set_security, kit, "D:P" + USERS_MODIFY)
        tried("B changes kit.json", write, kit / "kit.json", '{"wrist_camera": true}')
        own_b = kit_calib.ensure_own_folder(kit, b[1], True)
        tried("B writes in its own folder", write, own_b / "x")
        notes["B judges both"] = [kit_calib.folder_verdict(path) for path in (own_a, own_b)]
        # kit.json made anew by B: whoever makes a file owns it, and may still not shut the others out of it
        tried("B makes kit.json anew", lambda: (os.unlink(kit / "kit.json"), write(kit / "kit.json", "{}")))
        tried("B shuts the others out of kit.json", kit_calib.SYSTEM.set_security, kit / "kit.json",
              "D:P(A;;FA;;;" + b[1] + ")")
        os.mkdir(calib / (a[1] + ".2"))                                      # a squatted name
    notes["owners of the two"] = [kit_calib.SYSTEM.facts(path).owner for path in (own_a, own_b)]
    notes["names of the two"] = [own_a.name, own_b.name]
    notes["the squatted name"] = kit_calib.folder_verdict(calib / (a[1] + ".2"))
    notes["A's arm check"] = read(check) if check.exists() else None
    with as_user(a[0], a[2]):
        tried("A changes what B made anew", write, kit / "kit.json", '{"wrist_camera": false}')
        kit_calib.SYSTEM.set_security(own_a, "D:P(A;OICI;FA;;;" + a[1] + ")" + USERS_MODIFY)
        notes["A's folder once A opened it"] = kit_calib.folder_verdict(own_a)
        notes["repaired"] = [kit_calib.ensure_own_folder(kit, a[1], True) == own_a, kit_calib.folder_verdict(own_a)]
    with as_user(b[0], b[2]):
        tried("B reads A's arm check after the repair", read, check)
        tried("B overwrites A's arm check after the repair", write, check)
    return {"results": results, "notes": notes}


def the_administrator_first(parent, sid):
    """The first start of an account that is an administrator, elevated: the folder is the person's, not the group's."""
    folder = kit_calib.ensure_own_folder(Path(parent) / "kit", sid, True)
    return [kit_calib.SYSTEM.facts(folder).owner == sid, kit_calib.folder_verdict(folder)]


def main():
    lines = [sys.stdin.readline().lstrip("\ufeff").rstrip("\r\n") for _ in range(6)]     # PowerShell's, with or without its mark
    parent = Path(sys.argv[1])
    if parent.exists():
        sys.exit("kit_acl_probe: {} is there already".format(parent))
    try:
        said = probe(parent, lines[:3], lines[3:])
        from edubotics_station import ports

        said["notes"]["an elevated first start"] = the_administrator_first(parent, ports.user_sid())
    finally:
        for folder in parent.parent.glob(parent.name + "*"):
            shutil.rmtree(folder, ignore_errors=True)
    print(json.dumps(said))
    return 0


if __name__ == "__main__":
    sys.exit(main())
