# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The Win32 calls of the sandbox that CPython's own ``_winapi`` has not (spec C, C6-03): every one with its declared types,
since ctypes hands an undeclared 64-bit handle on as 32 bits.

The widths are spelled out, never ``ctypes.wintypes``: its DWORD is a C ``long``, 64 bits wide off Windows, where the tests
hold each structure's size to the Windows SDK's.
"""

from __future__ import annotations

import ctypes
import functools

HANDLE = POINTER = SID = ctypes.c_void_p
BOOL = HRESULT = ctypes.c_int32
DWORD = ctypes.c_uint32
WORD = ctypes.c_uint16
SIZE = ctypes.c_size_t
TEXT = ctypes.c_wchar_p
OUT = ctypes.POINTER


class SecurityCapabilities(ctypes.Structure):
    _fields_ = [("AppContainerSid", SID), ("Capabilities", POINTER), ("CapabilityCount", DWORD), ("Reserved", DWORD)]


class StartupInfoEx(ctypes.Structure):
    _fields_ = [("cb", DWORD), ("lpReserved", TEXT), ("lpDesktop", TEXT), ("lpTitle", TEXT), ("dwX", DWORD),
                ("dwY", DWORD), ("dwXSize", DWORD), ("dwYSize", DWORD), ("dwXCountChars", DWORD),
                ("dwYCountChars", DWORD), ("dwFillAttribute", DWORD), ("dwFlags", DWORD), ("wShowWindow", WORD),
                ("cbReserved2", WORD), ("lpReserved2", POINTER), ("hStdInput", HANDLE), ("hStdOutput", HANDLE),
                ("hStdError", HANDLE), ("lpAttributeList", POINTER)]


class ProcessInformation(ctypes.Structure):
    _fields_ = [("hProcess", HANDLE), ("hThread", HANDLE), ("dwProcessId", DWORD), ("dwThreadId", DWORD)]


class CompletionPort(ctypes.Structure):
    """JOBOBJECT_ASSOCIATE_COMPLETION_PORT."""

    _fields_ = [("CompletionKey", POINTER), ("CompletionPort", HANDLE)]


class CpuRate(ctypes.Structure):
    """JOBOBJECT_CPU_RATE_CONTROL_INFORMATION with the union's CpuRate."""

    _fields_ = [("ControlFlags", DWORD), ("CpuRate", DWORD)]


class AppMemory(ctypes.Structure):
    """APP_MEMORY_INFORMATION, since Windows 10 1511."""

    _fields_ = [(name, ctypes.c_uint64) for name in ("AvailableCommit", "PrivateCommitUsage", "PeakPrivateCommitUsage",
                                                     "TotalCommitUsage")]


class JobAccounting(ctypes.Structure):       # JOBOBJECT_BASIC_AND_IO_ACCOUNTING_INFORMATION
    class IoCounters(ctypes.Structure):
        _fields_ = [(name, ctypes.c_uint64) for name in (
            "ReadOperationCount", "WriteOperationCount", "OtherOperationCount", "ReadTransferCount", "WriteTransferCount",
            "OtherTransferCount")]
    _fields_ = [("Times", ctypes.c_int64 * 4), ("TotalPageFaultCount", DWORD), ("TotalProcesses", DWORD),
                ("ActiveProcesses", DWORD), ("TotalTerminatedProcesses", DWORD), ("IoInfo", IoCounters)]


class ExplicitAccess(ctypes.Structure):
    """EXPLICIT_ACCESS_W, whose TRUSTEE_W begins with ``pMultipleTrustee``."""

    _fields_ = [("grfAccessPermissions", DWORD), ("grfAccessMode", DWORD), ("grfInheritance", DWORD),
                ("pMultipleTrustee", POINTER), ("MultipleTrusteeOperation", DWORD), ("TrusteeForm", DWORD),
                ("TrusteeType", DWORD), ("ptstrName", POINTER)]


class StreamData(ctypes.Structure):
    """WIN32_FIND_STREAM_DATA: the size, and a name of MAX_PATH + 36 characters of 16 bits."""

    _fields_ = [("StreamSize", ctypes.c_int64), ("cStreamName", WORD * 296)]


NO_SEARCH = HANDLE(-1).value                 # INVALID_HANDLE_VALUE, FindFirstStreamW's „nothing found"

_WIN32_CALLS = {
    "kernel32": {
        "CloseHandle": (BOOL, (HANDLE,)),
        "LocalFree": (POINTER, (POINTER,)),
        "GetProcessInformation": (BOOL, (HANDLE, ctypes.c_int, OUT(AppMemory), DWORD)),
        "FindFirstStreamW": (HANDLE, (TEXT, ctypes.c_int, OUT(StreamData), DWORD)),
        "FindNextStreamW": (BOOL, (HANDLE, OUT(StreamData))),
        "FindClose": (BOOL, (HANDLE,)),
        "SetInformationJobObject": (BOOL, (HANDLE, ctypes.c_int, POINTER, DWORD)),
        "QueryInformationJobObject": (BOOL, (HANDLE, ctypes.c_int, POINTER, DWORD, POINTER)),
        "GetCurrentProcess": (HANDLE, ()),
        "SetPriorityClass": (BOOL, (HANDLE, DWORD)),
        "CreateIoCompletionPort": (HANDLE, (HANDLE, HANDLE, SIZE, DWORD)),
        "GetQueuedCompletionStatus": (BOOL, (HANDLE, OUT(DWORD), OUT(SIZE), OUT(POINTER), DWORD)),
        "InitializeProcThreadAttributeList": (BOOL, (POINTER, DWORD, DWORD, OUT(SIZE))),
        "UpdateProcThreadAttribute": (BOOL, (POINTER, DWORD, SIZE, POINTER, SIZE, POINTER, POINTER)),
        "DeleteProcThreadAttributeList": (None, (POINTER,)),
        "CreateProcessW": (BOOL, (TEXT, POINTER, POINTER, POINTER, BOOL, DWORD, POINTER, TEXT, OUT(StartupInfoEx),
                                  OUT(ProcessInformation))),
    },
    "advapi32": {
        "ConvertStringSidToSidW": (BOOL, (TEXT, OUT(SID))),
        "FreeSid": (POINTER, (SID,)),
        "OpenProcessToken": (BOOL, (HANDLE, DWORD, OUT(HANDLE))),
        "ConvertStringSecurityDescriptorToSecurityDescriptorW": (BOOL, (TEXT, DWORD, OUT(POINTER), OUT(DWORD))),
        "ConvertSecurityDescriptorToStringSecurityDescriptorW": (BOOL, (POINTER, DWORD, DWORD, OUT(POINTER), OUT(DWORD))),
        "SetFileSecurityW": (BOOL, (TEXT, DWORD, POINTER)),
        "RegSetKeySecurity": (ctypes.c_long, (HANDLE, DWORD, POINTER)),
        "GetNamedSecurityInfoW": (DWORD, (TEXT, ctypes.c_int, DWORD, OUT(POINTER), OUT(POINTER), OUT(POINTER),
                                          OUT(POINTER), OUT(POINTER))),
        "SetNamedSecurityInfoW": (DWORD, (TEXT, ctypes.c_int, DWORD, SID, SID, POINTER, POINTER)),
        "SetEntriesInAclW": (DWORD, (DWORD, OUT(ExplicitAccess), POINTER, OUT(POINTER))),
    },
    "userenv": {
        "CreateAppContainerProfile": (HRESULT, (TEXT, TEXT, TEXT, POINTER, DWORD, OUT(SID))),
        "GetAppContainerFolderPath": (HRESULT, (TEXT, OUT(POINTER))),
    },
    "ole32": {
        "CoTaskMemFree": (None, (POINTER,)),
    },
}


@functools.cache
def api():
    """The calls by their names."""
    found = type("Win32", (), {})()
    for library, functions in _WIN32_CALLS.items():
        dll = ctypes.WinDLL(library, use_last_error=True)
        for name, (restype, argtypes) in functions.items():
            function = getattr(dll, name)
            function.restype, function.argtypes = restype, argtypes
            setattr(found, name, function)
    return found


def check(ok, what: str):
    """``ok``, or the last error as an ``OSError`` with its ``winerror``."""
    if not ok:
        raise ctypes.WinError(ctypes.get_last_error(), f"{what} failed")
    return ok


def check_code(code: int, what: str) -> None:
    """For a call that answers its Win32 error."""
    if code:
        raise ctypes.WinError(code, f"{what} failed")


def check_hresult(result: int, what: str) -> None:
    """For a call that answers an HRESULT; one made of a Win32 error raises that error."""
    if result < 0:
        code = result & 0xFFFFFFFF           # an OSError takes no number above a C long's, so another one stays signed
        raise ctypes.WinError(code & 0xFFFF if code >> 16 == 0x8007 else result, f"{what} failed (0x{code:08X})")


class Sid:
    """The SID ``text`` names, as an address for the ``with`` block."""

    def __init__(self, text: str) -> None:
        self._text = text
        self._address = SID()

    def __enter__(self):
        check(api().ConvertStringSidToSidW(self._text, ctypes.byref(self._address)), "ConvertStringSidToSidW")
        return self._address

    def __exit__(self, *_exc) -> None:
        api().LocalFree(self._address)
