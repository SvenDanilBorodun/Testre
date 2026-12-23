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
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "engine"))
from edubotics_proc import kit_calib  # noqa: E402
from edubotics_runtime import logger  # noqa: E402
from edubotics_station import kit_state, policy  # noqa: E402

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
    parent, results, notes = Path(parent), {}, {"log": []}
    logger.SINK.emit = notes["log"].append                   # Windows PowerShell takes a line on stderr for a failure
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

    def kit_of(account):
        return kit_state.KitState(kit, True, policy.Account(account[1], account[0]))

    def take_and_let_go(account):
        station = kit_of(account)
        refusal = station.take("environment")
        named = station.holder()
        station.release()
        if refusal is not None:
            raise PermissionError(refusal)
        return named == account[0]

    def marked(path):
        os.chmod(path, 0o444)                                                # „Schreibgeschützt“
        if os.stat(path).st_mode & 0o200:
            raise PermissionError("it is not marked")

    with as_user(a[0], a[2]):
        own_a = kit_calib.ensure_own_folder(kit, a[1], True)
        (own_a / "calibration").mkdir()
        write(own_a / "calibration" / "arm_check.json", "A's")
        tried("A sets the wrist camera", lambda: kit_of(a).change(wrist_camera=True).wrist_camera)
        tried("A takes the robot and lets go", take_and_let_go, a)
        notes["A judges its folder"] = kit_calib.folder_verdict(own_a)
        notes["A judges its arm check"] = kit_calib.file_verdict(own_a / "calibration" / "arm_check.json", a[1])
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
        tried("B sets the tower's profile", lambda: kit_of(b).change(scene_camera_profile="tower_v1").scene_camera_profile)
        notes["what B reads"] = list(kit_of(b).read()[1:3])
        tried("B takes the robot and lets go", take_and_let_go, b)
        own_b = kit_calib.ensure_own_folder(kit, b[1], True)
        tried("B writes in its own folder", write, own_b / "x")
        notes["B judges both"] = [kit_calib.folder_verdict(path) for path in (own_a, own_b)]
        made = own_b / "made elsewhere"                                      # an administrator may move it, not read it
        kit_calib.SYSTEM.make_file(made, "D:P(A;;FA;;;" + b[1] + ")(A;;0x130080;;;BA)")
        for name in kit_calib.KIT_FILES:
            tried("B deletes " + name, os.unlink, kit / name)
            tried("B renames " + name, os.rename, kit / name, own_b / name)
            tried("B replaces " + name + " with one made elsewhere", os.replace, made, kit / name)
            tried("B shuts the others out of " + name, kit_calib.SYSTEM.set_security, kit / name, "D:P(A;;FA;;;" + b[1] + ")")
            tried("B marks " + name + " read-only", marked, kit / name)
        tried("B moves a file into the kit", os.rename, made, kit / "x")
        tried("B makes a file in the kit", write, kit / "x")
        os.mkdir(calib / (a[1] + ".2"))                                      # a squatted name
    notes["owners of the two"] = [kit_calib.SYSTEM.facts(path).owner for path in (own_a, own_b)]
    notes["names of the two"] = [own_a.name, own_b.name]
    notes["the squatted name"] = kit_calib.folder_verdict(calib / (a[1] + ".2"))
    notes["A's arm check"] = read(check) if check.exists() else None
    # what B may do is write IN kit.json: here a right sum over a number without a next one and half a letter
    def forge():
        text = b'4611686018427387903 {"schema": 1, "camera_roles": [{"path": "gone", "name": "\\ud800", "role": "scene"}]}'
        line = hashlib.sha256(text).hexdigest().encode("ascii") + b" " + text
        number = kit_state._open_as_it_is(kit / "kit.json", kit_state.WRITE, kit_state.ALL_OTHERS, make=False)
        try:
            return os.write(number, line.ljust(kit_state.SLOT) * 2)
        finally:
            os.close(number)

    with as_user(b[0], b[2]):
        tried("B overwrites what kit.json says", forge)
    with as_user(a[0], a[2]):
        notes["A after B's writing"] = list(kit_of(a).read()[:3])
        tried("A sets the wrist camera after it", lambda: kit_of(a).change(wrist_camera=True).wrist_camera)
        notes["what is kept"] = kit_of(a).read().wrist_camera
    # both files made by a user, one marked and one shut; the installer runs again (an update)
    with as_user(b[0], b[2]):
        write(own_b / "old kit", '{"schema": 1, "station_id": "0123456789abcdef", "wrist_camera": true}')
        os.chmod(own_b / "old kit", 0o444)
    os.replace(own_b / "old kit", kit / "kit.json")
    os.replace(made, kit / "owner.lock")
    kit_calib.apply_installer_acl(kit)
    notes["owners of the files"] = [kit_calib.SYSTEM.facts(kit / name).owner for name in kit_calib.KIT_FILES]
    with as_user(a[0], a[2]):
        notes["a user's own file"] = list(kit_of(a).read()[:3])
        tried("A sets the wrist camera in the new one", lambda: kit_of(a).change(wrist_camera=True).wrist_camera)
        tried("A takes the robot after it", take_and_let_go, a)
    # only looked at: whether an administrator can even move what a user shut to everybody (the installer's, C7-01)
    with as_user(b[0], b[2]):
        kit_calib.SYSTEM.make_folder(str(parent) + "-shut", "D:P(A;OICI;FA;;;" + b[1] + ")")
    try:
        os.rename(str(parent) + "-shut", str(parent) + "-moved")
        notes["what a user shut to everybody"] = "moved"
    except OSError as error:
        notes["what a user shut to everybody"] = "{} {}".format(type(error).__name__, getattr(error, "winerror", None))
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
