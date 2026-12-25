# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What the container may read of the app (spec C, C6-03 item 1): the sandbox's own folder, and nothing else of it.

A contained process reads a file only where the access list names its package SID (or ALL APPLICATION PACKAGES, which stands
on Program Files, is missing under ``%LOCALAPPDATA%`` and is taken off hardened PCs, so it is never relied on). One entry
on ONE folder, handed down to all in it. In a per-user install the broker writes it; under Program Files the per-machine
installer does, elevated, for every account at once, because the container's name is one constant:

    python -X utf8 -I -m edubotics_sandbox.win_acl --grant-runtime <the sandbox's folder>
"""

from __future__ import annotations

import contextlib
import ctypes
import errno
import logging
import os
import re
import sys
from typing import Optional

from edubotics_proc.sandbox import CONTAINER_NAME, package_sid
from edubotics_sandbox import win_api
from edubotics_sandbox.win_api import api, check, check_code

READ_AND_EXECUTE = 0x1200A9                  # FILE_GENERIC_READ | FILE_GENERIC_EXECUTE
_SE_FILE_OBJECT = 1
_DACL_SECURITY_INFORMATION = 0x4
_UNPROTECTED = 0x20000000                    # UNPROTECTED_DACL_SECURITY_INFORMATION: with what the folder hands down
_NOTHING_OF_ITS_OWN = b"\2\0\x08\0\0\0\0\0"        # an ACL without an entry
_GRANT_ACCESS = 1
_TO_EVERYTHING_BELOW = 0x3                   # OBJECT_INHERIT_ACE | CONTAINER_INHERIT_ACE
_TRUSTEE_IS_SID = 0
_WRITE_DAC = 0x40000
_OPEN_LINK = 8                               # REG_OPTION_OPEN_LINK: a link itself, not the key it leads to
_EVERYBODY = "D:(A;;FA;;;WD)"
_USERS_ALONE = "D:P(A;OICI;KA;;;{user})(A;OICI;KA;;;SY)(A;OICI;KA;;;BA)"   # the user, Windows, the administrators
_CONTAINERS = r"Software\Classes\Local Settings\Software\Microsoft\Windows\CurrentVersion\AppContainer"
_SDDL_REVISION_1 = 1
_log = logging.getLogger("edubotics_sandbox")


def grant_runtime(sid_text: str, folder) -> None:
    """Read and execute for the container on ``folder`` and all in it, looked at file by file afterwards. An entry it has
    already stays one entry. ``PermissionError`` where the folder is not ours to share or a file of it stays shut."""
    path = os.path.abspath(folder)
    old, new, descriptor = win_api.POINTER(), win_api.POINTER(), win_api.POINTER()
    check_code(api().GetNamedSecurityInfoW(path, _SE_FILE_OBJECT, _DACL_SECURITY_INFORMATION, None, None,
                                           ctypes.byref(old), None, ctypes.byref(descriptor)), "GetNamedSecurityInfoW")
    try:
        with win_api.Sid(sid_text) as sid:
            entry = win_api.ExplicitAccess(grfAccessPermissions=READ_AND_EXECUTE, grfAccessMode=_GRANT_ACCESS,
                                           grfInheritance=_TO_EVERYTHING_BELOW, TrusteeForm=_TRUSTEE_IS_SID,
                                           ptstrName=sid)
            check_code(api().SetEntriesInAclW(1, ctypes.byref(entry), old, ctypes.byref(new)), "SetEntriesInAclW")
        check_code(api().SetNamedSecurityInfoW(path, _SE_FILE_OBJECT, _DACL_SECURITY_INFORMATION, None, None, new, None),
                   "SetNamedSecurityInfoW")
    finally:
        api().LocalFree(new)
        api().LocalFree(descriptor)
    # Windows hands the entry down, but not to a file with a PROTECTED list, as JDK's jar tool leaves one (runs 51450109919,
    # 51465037725). Such a one drops its list and takes what its folder hands down.
    for shut in _unshared(sid_text, path):
        check_code(api().SetNamedSecurityInfoW(shut, _SE_FILE_OBJECT, _DACL_SECURITY_INFORMATION | _UNPROTECTED, None, None,
                                               _NOTHING_OF_ITS_OWN, None), f"SetNamedSecurityInfoW({shut})")
    if (shut := first_unshared(sid_text, path)) is not None:
        raise PermissionError(5, f"the container cannot read {shut}")


def first_unshared(sid_text: str, folder) -> Optional[str]:
    """The first file or folder of the tree the container may not read, or ``None``."""
    return next(_unshared(sid_text, os.path.abspath(folder)), None)


def _unshared(sid_text: str, folder: str):
    if not _lets_in(sid_text, folder):
        yield folder
    for place, folders, files in os.walk(folder):
        folders.sort()
        for name in sorted(folders + files):
            if not _lets_in(sid_text, os.path.join(place, name)):
                yield os.path.join(place, name)


def _lets_in(sid_text: str, path: str) -> bool:
    """Whether the access list has an entry that names the container, counts for ``path`` itself and grants enough."""
    descriptor, text = win_api.POINTER(), win_api.POINTER()
    check_code(api().GetNamedSecurityInfoW(path, _SE_FILE_OBJECT, _DACL_SECURITY_INFORMATION, None, None, None, None,
                                           ctypes.byref(descriptor)), f"GetNamedSecurityInfoW({path})")
    try:
        check(api().ConvertSecurityDescriptorToStringSecurityDescriptorW(
            descriptor, _SDDL_REVISION_1, _DACL_SECURITY_INFORMATION, ctypes.byref(text), None), "the access list's text")
        entries = re.findall(r"\(A;([A-Z]*);([^;]*);;;([^;)]*)\)", ctypes.wstring_at(text.value))
    finally:
        api().LocalFree(text)
        api().LocalFree(descriptor)
    return any(who == sid_text and "IO" not in flags and _covers(rights) for flags, rights, who in entries)


def _covers(rights: str) -> bool:
    """SDDL writes a mask as a number or, where there is one, by its letters: FA is all of a file's."""
    return rights == "FA" or (rights.startswith("0x") and int(rights, 16) & READ_AND_EXECUTE == READ_AND_EXECUTE)


@contextlib.contextmanager
def _descriptor(sddl: str):
    made = win_api.POINTER()
    check(api().ConvertStringSecurityDescriptorToSecurityDescriptorW(sddl, _SDDL_REVISION_1, ctypes.byref(made), None),
          "the security descriptor")
    try:
        yield made
    finally:
        api().LocalFree(made)


def let_everybody_in(path: str) -> None:
    """Replace the access list of ONE file or folder that is about to be removed: a program may have shut the broker out of
    what it made. ``SetFileSecurityW`` hands nothing down, so nothing a link below it leads to is touched."""
    with _descriptor(_EVERYBODY) as descriptor:
        check(api().SetFileSecurityW(path, _DACL_SECURITY_INFORMATION, descriptor), "SetFileSecurityW")


def its_registry() -> dict[str, bool]:
    """Everything Windows keeps for the container in the user's registry: each key, and whether it is taken from the container
    itself or only what lies below it. Its mapping stays as Windows made it: a program cannot write there, and Windows looks
    the container's name up in it. **The one list of it:** ``take_its_registry`` closes by it, and the escape matrix has
    Windows make the container anew and is red when that makes more. (Its folder is ``run_folder``'s, and what the kernel
    keeps for it goes with its last program.)"""
    return {f"{_CONTAINERS}\\Storage\\{CONTAINER_NAME.lower()}": True, f"{_CONTAINERS}\\Mappings\\{package_sid()}": False}


def take_its_registry(user_sid: str) -> None:
    """A container may write what Windows keeps for it, and what is written there outlives every program and every start of
    the app; nobody would count it. No program needs it, so each key becomes the user's alone, by itself: Windows lays an open
    ``Children`` below, which the list of the one above does not reach. This is done before the first program ever runs and
    before every later one, so none of them can write there, and none could read what an older build let one leave.
    ``OSError`` where a key stays open, and no program starts."""
    import winreg

    places = its_registry()
    with _descriptor(_USERS_ALONE.format(user=user_sid)) as descriptor:
        waiting = list(places.items())
        while waiting:
            path, taken = waiting.pop()
            try:
                if taken:                    # first: who shut the user out of a key he owns left him this one right
                    with _the_key(path, _WRITE_DAC) as key:
                        check_code(api().RegSetKeySecurity(int(key), _DACL_SECURITY_INFORMATION, descriptor),
                                   f"RegSetKeySecurity({path})")
                with _the_key(path, winreg.KEY_READ) as key:
                    waiting += [(f"{path}\\{winreg.EnumKey(key, number)}", True) for number in range(winreg.QueryInfoKey(key)[0])]
            except FileNotFoundError:
                if path in places:
                    _log.warning("Windows keeps nothing at %s: there is nothing to close", path)


def _the_key(path: str, rights: int):
    """A key of the user's itself, never where a link leads. An error names it, for whoever has to repair it."""
    import winreg
    try:
        return winreg.OpenKey(winreg.HKEY_CURRENT_USER, path, _OPEN_LINK, rights)
    except ValueError as error:              # the kernel takes a name with a NUL in it, and Win32 cannot spell one
        raise OSError(errno.EINVAL, str(error), path) from error
    except OSError as error:
        error.filename = path
        raise


def main(argv: list[str]) -> int:
    if len(argv) != 2 or argv[0] != "--grant-runtime":
        print("usage: python -m edubotics_sandbox.win_acl --grant-runtime <folder>", file=sys.stderr)
        return 2
    try:
        grant_runtime(package_sid(), argv[1])
    except OSError as error:
        print(f"the sandbox's folder could not be shared with its container: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
