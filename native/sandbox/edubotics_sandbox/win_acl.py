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
import os
import sys

from edubotics_sandbox import package_sid, win_api
from edubotics_sandbox.win_api import api, check, check_code

READ_AND_EXECUTE = 0x1200A9                  # FILE_GENERIC_READ | FILE_GENERIC_EXECUTE
_SE_FILE_OBJECT = 1
_DACL_SECURITY_INFORMATION = 0x4
_GRANT_ACCESS = 1
_TO_EVERYTHING_BELOW = 0x3                   # OBJECT_INHERIT_ACE | CONTAINER_INHERIT_ACE
_TRUSTEE_IS_SID = 0
_WRITE_DAC = 0x40000
_EVERYBODY = "D:(A;;FA;;;WD)"
_USERS_ALONE = "D:P(A;OICI;KA;;;{user})(A;OICI;KA;;;SY)(A;OICI;KA;;;BA)"   # the user, Windows, the administrators
_STORE = r"Software\Classes\Local Settings\Software\Microsoft\Windows\CurrentVersion\AppContainer\Storage"
_SDDL_REVISION_1 = 1


def grant_runtime(sid_text: str, folder) -> None:
    """Read and execute for the container on ``folder`` and all in it. An entry it has already stays one entry, and Windows
    writes it to every file again: a grant that was cut short is made whole. ``PermissionError`` where the folder is
    not ours to share."""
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


def take_its_registry(container_name: str, user_sid: str) -> None:
    """Windows gives a container one key of the user's registry to write, which outlives every program and which nobody would
    count or empty. No program needs it, so it becomes the user's alone. Before anything runs, whenever Windows may have
    made it again."""
    import winreg

    with _descriptor(_USERS_ALONE.format(user=user_sid)) as descriptor, contextlib.suppress(FileNotFoundError):
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, f"{_STORE}\\{container_name.lower()}", 0, _WRITE_DAC) as key:
            check_code(api().RegSetKeySecurity(int(key), _DACL_SECURITY_INFORMATION, descriptor), "RegSetKeySecurity")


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
