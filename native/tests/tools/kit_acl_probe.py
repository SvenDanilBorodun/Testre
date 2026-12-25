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


def linked(path, target):
    """What a standard user can put anywhere he may write: a junction; elsewhere a symbolic link. By Windows' own calls, which ask
    whom this thread acts as: ``_winapi.CreateJunction`` asks for the process's token first, and a thread that acts as a standard
    user is refused that one (WinError 5 on the leg, before anything was made)."""
    if sys.platform != "win32":
        os.symlink(target, path, target_is_directory=True)
        return
    import ctypes
    import struct
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateFileW.restype = wintypes.HANDLE
    kernel32.CreateFileW.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD,
                                     wintypes.DWORD, wintypes.HANDLE)
    kernel32.DeviceIoControl.argtypes = (wintypes.HANDLE, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p,
                                         wintypes.DWORD, ctypes.c_void_p, ctypes.c_void_p)
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    os.mkdir(path)
    handle = kernel32.CreateFileW(str(path), 0x40000000, 0, None, 3, 0x02200000, None)               # GENERIC_WRITE, itself
    if handle in (None, ctypes.c_void_p(-1).value):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        real, shown = ("\\??\\" + str(target)).encode("utf-16-le"), str(target).encode("utf-16-le")
        names = struct.pack("<4H", 0, len(real), len(real) + 2, len(shown)) + real + b"\0\0" + shown + b"\0\0"
        data = struct.pack("<IHH", 0xA0000003, len(names), 0) + names                                # IO_REPARSE_TAG_MOUNT_POINT
        got = wintypes.DWORD()
        if not kernel32.DeviceIoControl(handle, 0x000900A4, data, len(data), None, 0, ctypes.byref(got), None):
            raise ctypes.WinError(ctypes.get_last_error())                                           # FSCTL_SET_REPARSE_POINT
    finally:
        kernel32.CloseHandle(handle)


def probe(parent, a, b, said):
    """``a`` and ``b``: ``(name, sid, password)``. Everything goes into ``said`` at once: ``results`` has a word for each
    action a user tries, ``notes`` what is so afterwards. No step ends the probe, and none is missing without a word: one that
    failed stands there with its error."""
    parent, results, notes = Path(parent), said["results"], said["notes"]
    logger.SINK.emit = said["log"].append                    # Windows PowerShell takes a line on stderr for a failure
    kit = parent / "kit"
    calib = kit / "calib"
    own_a, own_b = calib / a[1], calib / b[1]
    check, made = own_a / "calibration" / "arm_check.json", own_b / "made elsewhere"

    def words(error):
        return "failed: {}: {}".format(type(error).__name__, error)[:600]

    def tried(name, action, *arguments):
        try:
            action(*arguments)
            results[name] = "done"
        except PermissionError:
            results[name] = "denied"
        except Exception as error:
            results[name] = words(error)

    def noted(name, look, *arguments):
        try:
            notes[name] = look(*arguments)
        except Exception as error:
            notes[name] = words(error)

    def write(path, text="x"):
        with open(path, "w") as file:
            file.write(text)

    def read(path):
        with open(path) as file:
            return file.read()

    def owners(*paths):
        return [kit_calib.SYSTEM.facts(path).owner for path in paths]

    def kit_of(account):
        return kit_state.KitState(kit, True, policy.Account(account[1], account[0]))

    def the_kit(account):
        state = kit_of(account).read()
        return [len(state.camera_roles), state.scene_camera_profile, state.wrist_camera]

    def take_and_let_go(account):
        station = kit_of(account)
        refusal = station.take("environment")
        named = station.holder()
        station.release()
        if refusal is not None or named != account[0]:
            raise ValueError("{} / {}".format(refusal, named))

    def marked(path):
        os.chmod(path, 0o444)                                                # „Schreibgeschützt“
        if os.stat(path).st_mode & 0o200:
            raise PermissionError("it is not marked")

    shut = Path(str(parent) + "-shut")

    def moved_by_name():
        """What an administrator may not: the reason for ``Windows.move``."""
        try:
            os.rename(shut, str(shut) + "-moved")
        except OSError as error:
            return "refused, number {}".format(getattr(error, "winerror", None))
        os.rename(str(shut) + "-moved", shut)
        return "moved"

    # ── the installer, after a user was first; the look at a rename by name comes before the first ``move`` switches this
    #    process' rights on ──
    with as_user(b[0], b[2]):
        noted("B is first", lambda: (kit.mkdir(parents=True), write(kit / "forged")) and True)
        noted("B shuts a folder", kit_calib.SYSTEM.make_folder, shut, "D:P(A;OICI;FA;;;" + b[1] + ")")
    noted("it is moved by its name", moved_by_name)
    noted("squatted owner", lambda: owners(parent)[0])
    noted("the installer", kit_calib.apply_installer_acl, kit)
    noted("owners", owners, parent, kit, calib, *(kit / name for name in kit_calib.KIT_FILES))
    noted("forged is gone", lambda: not (kit / "forged").exists())
    noted("the installer again", kit_calib.apply_installer_acl, kit)

    # ── what each of the two may do ──
    with as_user(a[0], a[2]):
        noted("A's folder", lambda: kit_calib.ensure_own_folder(kit, a[1], True) == own_a)
        noted("A's arm check is made", lambda: ((own_a / "calibration").mkdir(), write(check, "A's")) and True)
        tried("A sets the wrist camera", lambda: kit_of(a).change(wrist_camera=True))
        tried("A takes the robot and lets go", take_and_let_go, a)
        noted("A judges its folder", kit_calib.folder_verdict, own_a)
        noted("A judges its arm check", kit_calib.file_verdict, check, a[1])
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
        noted("what B reads", the_kit, b)
        tried("B sets the tower's profile", lambda: kit_of(b).change(scene_camera_profile="tower_v1"))
        noted("what B set", the_kit, b)
        tried("B takes the robot and lets go", take_and_let_go, b)
        noted("B's folder", lambda: kit_calib.ensure_own_folder(kit, b[1], True) == own_b)
        tried("B writes in its own folder", write, own_b / "x")
        noted("B judges both", lambda: [kit_calib.folder_verdict(path) for path in (own_a, own_b)])
        # an administrator may move it, not read it
        noted("B makes a file of its own", kit_calib.SYSTEM.make_file, made, "D:P(A;;FA;;;" + b[1] + ")(A;;0x130080;;;BA)")
        for name in kit_calib.KIT_FILES:
            tried("B deletes " + name, os.unlink, kit / name)
            tried("B renames " + name, os.rename, kit / name, own_b / name)
            tried("B replaces " + name + " with one made elsewhere", os.replace, made, kit / name)
            tried("B shuts the others out of " + name, kit_calib.SYSTEM.set_security, kit / name, "D:P(A;;FA;;;" + b[1] + ")")
            tried("B marks " + name + " read-only", marked, kit / name)
        tried("B moves a file into the kit", os.rename, made, kit / "x")
        tried("B makes a file in the kit", write, kit / "x")
        noted("B takes the next name of A's folder", os.mkdir, calib / (a[1] + ".2"))
    noted("owners of the two", owners, own_a, own_b)
    noted("the squatted name", kit_calib.folder_verdict, calib / (a[1] + ".2"))
    noted("A's arm check", read, check)

    # ── what B may do is write IN kit.json: here a right sum over a number without a next one, and half a letter ──
    def forge():
        text = b'4611686018427387903 {"schema": 1, "camera_roles": [{"path": "gone", "name": "\\ud800", "arrived": 1, "sure": "alone", "role": "scene"}]}'
        line = hashlib.sha256(text).hexdigest().encode("ascii") + b" " + text
        number = kit_state._open_as_it_is(kit / "kit.json", kit_state.WRITE, kit_state.ALL_OTHERS, make=False)
        try:
            os.write(number, line.ljust(kit_state.SLOT) * 2)
        finally:
            os.close(number)
    with as_user(b[0], b[2]):
        tried("B overwrites what kit.json says", forge)
    with as_user(a[0], a[2]):
        noted("A after B's writing", the_kit, a)
        tried("A sets the wrist camera after it", lambda: kit_of(a).change(wrist_camera=True))
        noted("what is kept", the_kit, a)

    # ── the installer again, with something else in each file's place: a user's own files, then a folder and a junction ──
    def files_of_a_user():
        os.replace(own_b / "old kit", kit / "kit.json")
        os.replace(made, kit / "owner.lock")
        kit_calib.apply_installer_acl(kit)
        return owners(*(kit / name for name in kit_calib.KIT_FILES))

    def no_files():
        for name in kit_calib.KIT_FILES:
            os.unlink(kit / name)
        os.mkdir(kit / "owner.lock")
        linked(kit / "kit.json", own_a)
        kit_calib.apply_installer_acl(kit)
        return [kit_calib.is_administrators_file(kit / name) for name in kit_calib.KIT_FILES] + [read(check)]
    with as_user(b[0], b[2]):
        noted("B makes an old kit", lambda: (write(own_b / "old kit", '{"schema": 1, "wrist_camera": true}'),
                                             os.chmod(own_b / "old kit", 0o444)) and True)
    noted("files of a user in their place", files_of_a_user)
    with as_user(a[0], a[2]):
        noted("a new kit after it", the_kit, a)
        tried("A sets the wrist camera in the new one", lambda: kit_of(a).change(wrist_camera=True))
        tried("A takes the robot after it", take_and_let_go, a)
    noted("a folder and a junction in their place", no_files)

    # ── a user was first and shut the folder to everybody, the administrators too ──
    def installed_over_it():
        kit_calib.apply_installer_acl(shut / "kit")
        return owners(shut, shut / "kit", shut / "kit" / "calib", *(shut / "kit" / name for name in kit_calib.KIT_FILES))
    noted("the installer over it", installed_over_it)

    # ── A opened its own folder to everybody; A's next start repairs it ──
    with as_user(a[0], a[2]):
        noted("A opens its folder", kit_calib.SYSTEM.set_security, own_a, "D:P(A;OICI;FA;;;" + a[1] + ")" + USERS_MODIFY)
        noted("A's folder once A opened it", kit_calib.folder_verdict, own_a)
        noted("repaired", lambda: [kit_calib.ensure_own_folder(kit, a[1], True) == own_a, kit_calib.folder_verdict(own_a)])
    with as_user(b[0], b[2]):
        tried("B reads A's arm check after the repair", read, check)
        tried("B overwrites A's arm check after the repair", write, check)

    # ── the calibrations of the two (C4-11): each reads the other's and neither can touch it. On this thread, which is the
    #    one that acts as somebody else ──
    kit_calib.within = lambda seconds, action: action()
    record_a, record_b = ({"created_utc": "20{}-01-01T00:00:00Z".format(year)} for year in (30, 20))
    list_a, inside_b = own_a / "calibration" / kit_calib.SEEN, own_b / "calibration"

    def newest():
        found = kit_calib.survey(calib)
        usable = [record for record in found.records if record.data is not None]     # one that may not be read is in the list as well
        return [record.folder for record in kit_calib.originals(usable)] + ["unread: " + name for name in found.unread]

    def seen(*marks):
        return json.dumps({"v": 1, "seen": marks, "holds": None, "code": ""})
    with as_user(a[0], a[2]):
        noted("A measures", lambda: (write(check, json.dumps(record_a)), write(list_a, seen())) and True)
    # What lies in A's folder under B's name, by every way there is; each is shown to lead to A's calibration, or it proves nothing.
    # Which of them Windows lets a standard user go is written down; the one it does not is gone by the administrator.
    def spare(number, inside=True):
        """Another folder of B's, as the product makes one; the others of the PC may read in it."""
        path = calib / "{}.{}".format(b[1], number)
        kit_calib.SYSTEM.make_folder(path, "O:" + b[1] + kit_calib.PRIVATE_SDDL.format(sid=b[1]) + kit_calib.OTHERS_READ_SDDL)
        if inside:
            os.mkdir(path / "calibration")
        return path / "calibration"

    def leads_to_a(path):
        return json.loads(read(path)) == record_a
    with as_user(b[0], b[2]):
        noted("a junction for the folder inside", lambda: (
            linked(spare(2, inside=False), own_a / "calibration"),
            leads_to_a(calib / (b[1] + ".2") / "calibration" / "arm_check.json"))[-1])
        noted("a junction for the folder", lambda: (
            linked(calib / (b[1] + ".3"), own_a), leads_to_a(calib / (b[1] + ".3") / "calibration" / "arm_check.json"))[-1])
        noted("B may link the file itself", lambda: (os.symlink(check, spare(4) / "arm_check.json"), True)[-1])
        noted("B may give the file a second name", lambda: (os.link(check, spare(5) / "arm_check.json"), True)[-1])
    for number, name in ((4, "a symbolic link for the file"), (5, "a second name of the file")):
        path = calib / "{}.{}".format(b[1], number) / "calibration" / "arm_check.json"
        noted(name, lambda path=path, make=(os.symlink if number == 4 else os.link): (
            None if os.path.lexists(path) else make(check, path), leads_to_a(path))[-1])
    with as_user(b[0], b[2]):
        noted("what all of that brings B", newest)
    with as_user(a[0], a[2]):
        noted("what all of that brings A", newest)

    def own_files():
        """The counter-check: the same three folders, B's own file where the way to A's had been. These count."""
        for number in (2, 4, 5):
            inside = calib / "{}.{}".format(b[1], number) / "calibration"
            if number == 2:
                (os.rmdir if sys.platform == "win32" else os.unlink)(inside)             # the junction, not what it leads to
                os.mkdir(inside)
            else:
                os.unlink(inside / "arm_check.json")
            write(inside / "arm_check.json", json.dumps({"created_utc": "20{}-01-01T00:00:00Z".format(20 - number)}))
        said = newest()
        for number in (2, 4, 5):
            os.unlink(calib / "{}.{}".format(b[1], number) / "calibration" / "arm_check.json")
        return said
    with as_user(b[0], b[2]):
        noted("what B's own files there bring", own_files)
        noted("A's is still there", lambda: json.loads(read(check)) == record_a)
        noted("B measures after A", lambda: (os.mkdir(inside_b), write(inside_b / "arm_check.json", json.dumps(record_b)),
                                             write(inside_b / kit_calib.SEEN, seen(kit_calib.fingerprint(record_a)))) and True)
        noted("the newest for B", newest)
        noted("B knows A's name", lambda: kit_calib.SYSTEM.name_of(a[1]) == a[0])
        tried("B holds A's folder while it looks", lambda: kit_calib.SYSTEM.held(own_a / "calibration").__enter__())
    with as_user(a[0], a[2]):
        noted("the newest for A", newest)
    with as_user(b[0], b[2]):
        tried("B writes in A's list", write, list_a)
        tried("B replaces A's list", os.replace, inside_b / kit_calib.SEEN, list_a)
        noted("B shuts its own calibration", kit_calib.SYSTEM.set_security, inside_b / "arm_check.json", "D:P(A;;FA;;;" + b[1] + ")")
    with as_user(a[0], a[2]):
        noted("what A sees of a shut one", newest)

    def of_an_administrator():
        """Whose a file is that an elevated app writes in a folder of its account."""
        write(own_a / "calibration" / "elevated", "x")
        return owners(own_a / "calibration" / "elevated")[0]
    noted("whose an elevated app's file is", of_an_administrator)

    def the_administrator_first():
        """The first start of an account that is an administrator, elevated: the folder is the person's, not the group's."""
        from edubotics_station import ports

        folder = kit_calib.ensure_own_folder(kit, ports.user_sid(), True)
        return [owners(folder) == [ports.user_sid()], kit_calib.folder_verdict(folder)]
    noted("an elevated first start", the_administrator_first)


def main():
    lines = [sys.stdin.readline().lstrip("\ufeff").rstrip("\r\n") for _ in range(6)]     # PowerShell's, with or without its mark
    parent = Path(sys.argv[1])
    if parent.exists():
        sys.exit("kit_acl_probe: {} is there already".format(parent))
    said = {"results": {}, "notes": {}, "log": []}
    try:
        probe(parent, lines[:3], lines[3:], said)
    except BaseException as error:               # a logon that failed: what was seen until then is said all the same
        said["ended early"] = "{}: {}".format(type(error).__name__, error)
    finally:
        for folder in parent.parent.glob(parent.name + "*"):
            shutil.rmtree(folder, ignore_errors=True)
        print(json.dumps(said))
    return 0


if __name__ == "__main__":
    sys.exit(main())
