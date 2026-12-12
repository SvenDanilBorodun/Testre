# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The Win32 surface of the sandbox spikes (spec B, B05): ctypes only, no third-party module.

The types are spelled with FIXED widths (``DWORD`` = 32 bits), never ``ctypes.wintypes``, whose
``DWORD`` is a C ``long`` and 64 bits wide off Windows: so every structure here has its Windows x64
layout on any 64-bit host, and ``test_native_spikes_sandbox.py`` holds each size and the offsets that
matter to the Windows SDK's values, off Windows. The functions are bound lazily, on Windows only
(``api()``), each with its argument and result types (a missing ``argtypes`` truncates a 64-bit handle).
"""

from __future__ import annotations

import ctypes
import sys

IS_WINDOWS = sys.platform == "win32"

BYTE = ctypes.c_uint8
WORD = ctypes.c_uint16
DWORD = ctypes.c_uint32
ULONG = ctypes.c_uint32
BOOL = ctypes.c_int32
HRESULT = ctypes.c_int32
HANDLE = ctypes.c_void_p
PVOID = ctypes.c_void_p
PSID = ctypes.c_void_p
SIZE_T = ctypes.c_size_t
ULONG_PTR = ctypes.c_size_t
DWORD64 = ctypes.c_uint64
LARGE_INTEGER = ctypes.c_int64
ULONGLONG = ctypes.c_uint64
LPWSTR = ctypes.c_wchar_p
LPCWSTR = ctypes.c_wchar_p

INFINITE = 0xFFFFFFFF
WAIT_OBJECT_0 = 0x0
WAIT_TIMEOUT = 0x102
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value

# Win32 errors the spikes name.
ERROR_FILE_NOT_FOUND = 2
ERROR_ACCESS_DENIED = 5
ERROR_INVALID_PARAMETER = 87
ERROR_BROKEN_PIPE = 109
ERROR_ALREADY_EXISTS = 183
ERROR_PIPE_BUSY = 231
ERROR_NO_DATA = 232
ERROR_PIPE_NOT_CONNECTED = 233
ERROR_PIPE_CONNECTED = 535
ERROR_OPERATION_ABORTED = 995
ERROR_IO_PENDING = 997
E_ALREADY_EXISTS = 0x800700B7          # HRESULT_FROM_WIN32(ERROR_ALREADY_EXISTS)


class OVERLAPPED(ctypes.Structure):
    _fields_ = [("Internal", ULONG_PTR), ("InternalHigh", ULONG_PTR), ("Offset", DWORD),
                ("OffsetHigh", DWORD), ("hEvent", HANDLE)]


class SECURITY_ATTRIBUTES(ctypes.Structure):
    _fields_ = [("nLength", DWORD), ("lpSecurityDescriptor", PVOID), ("bInheritHandle", BOOL)]


class SID_AND_ATTRIBUTES(ctypes.Structure):
    _fields_ = [("Sid", PSID), ("Attributes", DWORD)]


class SECURITY_CAPABILITIES(ctypes.Structure):
    _fields_ = [("AppContainerSid", PSID), ("Capabilities", ctypes.POINTER(SID_AND_ATTRIBUTES)),
                ("CapabilityCount", DWORD), ("Reserved", DWORD)]


class STARTUPINFOW(ctypes.Structure):
    _fields_ = [("cb", DWORD), ("lpReserved", LPWSTR), ("lpDesktop", LPWSTR), ("lpTitle", LPWSTR),
                ("dwX", DWORD), ("dwY", DWORD), ("dwXSize", DWORD), ("dwYSize", DWORD),
                ("dwXCountChars", DWORD), ("dwYCountChars", DWORD), ("dwFillAttribute", DWORD),
                ("dwFlags", DWORD), ("wShowWindow", WORD), ("cbReserved2", WORD), ("lpReserved2", PVOID),
                ("hStdInput", HANDLE), ("hStdOutput", HANDLE), ("hStdError", HANDLE)]


class STARTUPINFOEXW(ctypes.Structure):
    _fields_ = [("StartupInfo", STARTUPINFOW), ("lpAttributeList", PVOID)]


class PROCESS_INFORMATION(ctypes.Structure):
    _fields_ = [("hProcess", HANDLE), ("hThread", HANDLE), ("dwProcessId", DWORD), ("dwThreadId", DWORD)]


class JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
    _fields_ = [("PerProcessUserTimeLimit", LARGE_INTEGER), ("PerJobUserTimeLimit", LARGE_INTEGER),
                ("LimitFlags", DWORD), ("MinimumWorkingSetSize", SIZE_T), ("MaximumWorkingSetSize", SIZE_T),
                ("ActiveProcessLimit", DWORD), ("Affinity", ULONG_PTR), ("PriorityClass", DWORD),
                ("SchedulingClass", DWORD)]


class IO_COUNTERS(ctypes.Structure):
    _fields_ = [("ReadOperationCount", ULONGLONG), ("WriteOperationCount", ULONGLONG),
                ("OtherOperationCount", ULONGLONG), ("ReadTransferCount", ULONGLONG),
                ("WriteTransferCount", ULONGLONG), ("OtherTransferCount", ULONGLONG)]


class JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
    _fields_ = [("BasicLimitInformation", JOBOBJECT_BASIC_LIMIT_INFORMATION), ("IoInfo", IO_COUNTERS),
                ("ProcessMemoryLimit", SIZE_T), ("JobMemoryLimit", SIZE_T),
                ("PeakProcessMemoryUsed", SIZE_T), ("PeakJobMemoryUsed", SIZE_T)]


class JOBOBJECT_BASIC_UI_RESTRICTIONS(ctypes.Structure):
    _fields_ = [("UIRestrictionsClass", DWORD)]


class JOBOBJECT_CPU_RATE_CONTROL_INFORMATION(ctypes.Structure):
    _fields_ = [("ControlFlags", DWORD), ("CpuRate", DWORD)]       # the union's CpuRate member


class JOBOBJECT_ASSOCIATE_COMPLETION_PORT(ctypes.Structure):
    _fields_ = [("CompletionKey", PVOID), ("CompletionPort", HANDLE)]


class JOBOBJECT_BASIC_ACCOUNTING_INFORMATION(ctypes.Structure):
    _fields_ = [("TotalUserTime", LARGE_INTEGER), ("TotalKernelTime", LARGE_INTEGER),
                ("ThisPeriodTotalUserTime", LARGE_INTEGER), ("ThisPeriodTotalKernelTime", LARGE_INTEGER),
                ("TotalPageFaultCount", DWORD), ("TotalProcesses", DWORD), ("ActiveProcesses", DWORD),
                ("TotalTerminatedProcesses", DWORD)]


class DATA_BLOB(ctypes.Structure):
    _fields_ = [("cbData", DWORD), ("pbData", ctypes.POINTER(ctypes.c_ubyte))]


class USEROBJECTFLAGS(ctypes.Structure):
    _fields_ = [("fInherit", BOOL), ("fReserved", BOOL), ("dwFlags", DWORD)]


class SHELLEXECUTEINFOW(ctypes.Structure):
    _fields_ = [("cbSize", DWORD), ("fMask", ULONG), ("hwnd", HANDLE), ("lpVerb", LPCWSTR),
                ("lpFile", LPCWSTR), ("lpParameters", LPCWSTR), ("lpDirectory", LPCWSTR),
                ("nShow", ctypes.c_int32), ("hInstApp", HANDLE), ("lpIDList", PVOID), ("lpClass", LPCWSTR),
                ("hkeyClass", HANDLE), ("dwHotKey", DWORD), ("hIconOrMonitor", HANDLE), ("hProcess", HANDLE)]


# The x64 sizes and offsets of the Windows SDK, held by the tests.
X64_SIZES = {
    "OVERLAPPED": 32, "SECURITY_ATTRIBUTES": 24, "SID_AND_ATTRIBUTES": 16, "SECURITY_CAPABILITIES": 24,
    "STARTUPINFOW": 104, "STARTUPINFOEXW": 112, "PROCESS_INFORMATION": 24,
    "JOBOBJECT_BASIC_LIMIT_INFORMATION": 64, "IO_COUNTERS": 48, "JOBOBJECT_EXTENDED_LIMIT_INFORMATION": 144,
    "JOBOBJECT_BASIC_UI_RESTRICTIONS": 4, "JOBOBJECT_CPU_RATE_CONTROL_INFORMATION": 8,
    "JOBOBJECT_ASSOCIATE_COMPLETION_PORT": 16, "JOBOBJECT_BASIC_ACCOUNTING_INFORMATION": 48,
    "DATA_BLOB": 16, "SHELLEXECUTEINFOW": 112, "GUID": 16, "USEROBJECTFLAGS": 12,
}
X64_OFFSETS = {
    ("OVERLAPPED", "hEvent"): 24,
    ("STARTUPINFOW", "dwFlags"): 60, ("STARTUPINFOW", "hStdInput"): 80, ("STARTUPINFOW", "hStdError"): 96,
    ("STARTUPINFOEXW", "lpAttributeList"): 104,
    ("JOBOBJECT_BASIC_LIMIT_INFORMATION", "LimitFlags"): 16,
    ("JOBOBJECT_BASIC_LIMIT_INFORMATION", "ActiveProcessLimit"): 40,
    ("JOBOBJECT_BASIC_LIMIT_INFORMATION", "PriorityClass"): 56,
    ("JOBOBJECT_EXTENDED_LIMIT_INFORMATION", "ProcessMemoryLimit"): 112,
    ("JOBOBJECT_EXTENDED_LIMIT_INFORMATION", "JobMemoryLimit"): 120,
    ("SHELLEXECUTEINFOW", "nShow"): 48, ("SHELLEXECUTEINFOW", "hProcess"): 104,
    ("SECURITY_CAPABILITIES", "CapabilityCount"): 16,
}


def proc_thread_attribute(number, thread=False, input_=True, additive=False):
    """``ProcThreadAttributeValue`` of the SDK (winbase.h)."""
    return (number & 0xFFFF) | (0x10000 if thread else 0) | (0x20000 if input_ else 0) | (0x40000 if additive else 0)


PROC_THREAD_ATTRIBUTE_HANDLE_LIST = proc_thread_attribute(2)                    # 0x20002
PROC_THREAD_ATTRIBUTE_MITIGATION_POLICY = proc_thread_attribute(7)              # 0x20007
PROC_THREAD_ATTRIBUTE_SECURITY_CAPABILITIES = proc_thread_attribute(9)          # 0x20009
PROC_THREAD_ATTRIBUTE_ALL_APPLICATION_PACKAGES_POLICY = proc_thread_attribute(15)  # 0x2000F
PROCESS_CREATION_ALL_APPLICATION_PACKAGES_OPT_OUT = 0x1
PROCESS_CREATION_MITIGATION_POLICY_WIN32K_SYSTEM_CALL_DISABLE_ALWAYS_ON = 0x1 << 28

CREATE_SUSPENDED = 0x00000004
CREATE_UNICODE_ENVIRONMENT = 0x00000400
EXTENDED_STARTUPINFO_PRESENT = 0x00080000
CREATE_BREAKAWAY_FROM_JOB = 0x01000000
CREATE_NO_WINDOW = 0x08000000
STARTF_USESTDHANDLES = 0x00000100

_API = None


def api():  # pragma: no cover - Windows only
    """The bound functions (Windows only); one namespace, built once."""
    global _API
    if _API is not None:
        return _API
    if not IS_WINDOWS:
        raise OSError("the Win32 API exists on Windows only")
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    a = ctypes.WinDLL("advapi32", use_last_error=True)
    u = ctypes.WinDLL("userenv", use_last_error=True)
    c = ctypes.WinDLL("crypt32", use_last_error=True)
    us = ctypes.WinDLL("user32", use_last_error=True)
    POINTER = ctypes.POINTER

    def bind(dll, name, res, *args):
        fn = getattr(dll, name)
        fn.restype = res
        fn.argtypes = list(args)
        return fn

    ns = type("Win32", (), {})()
    # kernel32: handles, processes, events
    ns.CloseHandle = bind(k, "CloseHandle", BOOL, HANDLE)
    ns.GetCurrentProcess = bind(k, "GetCurrentProcess", HANDLE)
    ns.GetCurrentProcessId = bind(k, "GetCurrentProcessId", DWORD)
    ns.GetCurrentThreadId = bind(k, "GetCurrentThreadId", DWORD)
    ns.ProcessIdToSessionId = bind(k, "ProcessIdToSessionId", BOOL, DWORD, POINTER(DWORD))
    ns.OpenProcess = bind(k, "OpenProcess", HANDLE, DWORD, BOOL, DWORD)
    ns.TerminateProcess = bind(k, "TerminateProcess", BOOL, HANDLE, ctypes.c_uint32)
    ns.GetExitCodeProcess = bind(k, "GetExitCodeProcess", BOOL, HANDLE, POINTER(DWORD))
    ns.ResumeThread = bind(k, "ResumeThread", DWORD, HANDLE)
    ns.WaitForSingleObject = bind(k, "WaitForSingleObject", DWORD, HANDLE, DWORD)
    ns.CreateEventW = bind(k, "CreateEventW", HANDLE, PVOID, BOOL, BOOL, LPCWSTR)
    ns.SetEvent = bind(k, "SetEvent", BOOL, HANDLE)
    ns.CreateMutexW = bind(k, "CreateMutexW", HANDLE, PVOID, BOOL, LPCWSTR)
    ns.LocalFree = bind(k, "LocalFree", PVOID, PVOID)
    ns.IsProcessInJob = bind(k, "IsProcessInJob", BOOL, HANDLE, HANDLE, POINTER(BOOL))
    ns.GetPriorityClass = bind(k, "GetPriorityClass", DWORD, HANDLE)
    ns.CreateProcessW = bind(k, "CreateProcessW", BOOL, LPCWSTR, ctypes.c_wchar_p, PVOID, PVOID, BOOL, DWORD,
                             PVOID, LPCWSTR, POINTER(STARTUPINFOEXW), POINTER(PROCESS_INFORMATION))
    ns.InitializeProcThreadAttributeList = bind(k, "InitializeProcThreadAttributeList", BOOL, PVOID, DWORD,
                                                DWORD, POINTER(SIZE_T))
    ns.UpdateProcThreadAttribute = bind(k, "UpdateProcThreadAttribute", BOOL, PVOID, DWORD, ULONG_PTR, PVOID,
                                        SIZE_T, PVOID, PVOID)
    ns.DeleteProcThreadAttributeList = bind(k, "DeleteProcThreadAttributeList", None, PVOID)
    ns.GetAppContainerNamedObjectPath = bind(k, "GetAppContainerNamedObjectPath", BOOL, HANDLE, PSID, ULONG,
                                             ctypes.c_wchar_p, POINTER(ULONG))
    # kernel32: jobs and completion ports
    ns.CreateJobObjectW = bind(k, "CreateJobObjectW", HANDLE, PVOID, LPCWSTR)
    ns.SetInformationJobObject = bind(k, "SetInformationJobObject", BOOL, HANDLE, ctypes.c_int, PVOID, DWORD)
    ns.QueryInformationJobObject = bind(k, "QueryInformationJobObject", BOOL, HANDLE, ctypes.c_int, PVOID,
                                        DWORD, POINTER(DWORD))
    ns.AssignProcessToJobObject = bind(k, "AssignProcessToJobObject", BOOL, HANDLE, HANDLE)
    ns.TerminateJobObject = bind(k, "TerminateJobObject", BOOL, HANDLE, ctypes.c_uint32)
    ns.CreateIoCompletionPort = bind(k, "CreateIoCompletionPort", HANDLE, HANDLE, HANDLE, ULONG_PTR, DWORD)
    ns.GetQueuedCompletionStatus = bind(k, "GetQueuedCompletionStatus", BOOL, HANDLE, POINTER(DWORD),
                                        POINTER(ULONG_PTR), POINTER(PVOID), DWORD)
    # kernel32: files and pipes
    ns.CreateFileW = bind(k, "CreateFileW", HANDLE, LPCWSTR, DWORD, DWORD, PVOID, DWORD, DWORD, HANDLE)
    ns.ReadFile = bind(k, "ReadFile", BOOL, HANDLE, PVOID, DWORD, POINTER(DWORD), POINTER(OVERLAPPED))
    ns.WriteFile = bind(k, "WriteFile", BOOL, HANDLE, PVOID, DWORD, POINTER(DWORD), POINTER(OVERLAPPED))
    ns.GetOverlappedResult = bind(k, "GetOverlappedResult", BOOL, HANDLE, POINTER(OVERLAPPED), POINTER(DWORD), BOOL)
    ns.CancelIoEx = bind(k, "CancelIoEx", BOOL, HANDLE, POINTER(OVERLAPPED))
    ns.CreateNamedPipeW = bind(k, "CreateNamedPipeW", HANDLE, LPCWSTR, DWORD, DWORD, DWORD, DWORD, DWORD, DWORD,
                               POINTER(SECURITY_ATTRIBUTES))
    ns.ConnectNamedPipe = bind(k, "ConnectNamedPipe", BOOL, HANDLE, POINTER(OVERLAPPED))
    ns.DisconnectNamedPipe = bind(k, "DisconnectNamedPipe", BOOL, HANDLE)
    ns.WaitNamedPipeW = bind(k, "WaitNamedPipeW", BOOL, LPCWSTR, DWORD)
    ns.GetNamedPipeClientProcessId = bind(k, "GetNamedPipeClientProcessId", BOOL, HANDLE, POINTER(ULONG))
    # advapi32: SIDs and security descriptors
    ns.ConvertSidToStringSidW = bind(a, "ConvertSidToStringSidW", BOOL, PSID, POINTER(ctypes.c_void_p))
    ns.ConvertStringSidToSidW = bind(a, "ConvertStringSidToSidW", BOOL, LPCWSTR, POINTER(PSID))
    ns.FreeSid = bind(a, "FreeSid", PVOID, PSID)
    ns.ConvertStringSecurityDescriptorToSecurityDescriptorW = bind(
        a, "ConvertStringSecurityDescriptorToSecurityDescriptorW", BOOL, LPCWSTR, DWORD, POINTER(PVOID),
        POINTER(ULONG))
    ns.ConvertSecurityDescriptorToStringSecurityDescriptorW = bind(
        a, "ConvertSecurityDescriptorToStringSecurityDescriptorW", BOOL, PVOID, DWORD, DWORD,
        POINTER(ctypes.c_void_p), POINTER(ULONG))
    ns.GetSecurityInfo = bind(a, "GetSecurityInfo", DWORD, HANDLE, ctypes.c_int, DWORD, POINTER(PVOID),
                              POINTER(PVOID), POINTER(PVOID), POINTER(PVOID), POINTER(PVOID))
    ns.SetSecurityInfo = bind(a, "SetSecurityInfo", DWORD, HANDLE, ctypes.c_int, DWORD, PVOID, PVOID, PVOID, PVOID)
    ns.GetSecurityDescriptorDacl = bind(a, "GetSecurityDescriptorDacl", BOOL, PVOID, POINTER(BOOL), POINTER(PVOID),
                                        POINTER(BOOL))
    ns.OpenProcessToken = bind(a, "OpenProcessToken", BOOL, HANDLE, DWORD, POINTER(HANDLE))
    ns.GetTokenInformation = bind(a, "GetTokenInformation", BOOL, HANDLE, ctypes.c_int, PVOID, DWORD, POINTER(DWORD))
    # userenv: AppContainer profiles
    ns.CreateAppContainerProfile = bind(u, "CreateAppContainerProfile", HRESULT, LPCWSTR, LPCWSTR, LPCWSTR,
                                        POINTER(SID_AND_ATTRIBUTES), DWORD, POINTER(PSID))
    ns.DeriveAppContainerSidFromAppContainerName = bind(u, "DeriveAppContainerSidFromAppContainerName", HRESULT,
                                                        LPCWSTR, POINTER(PSID))
    ns.DeleteAppContainerProfile = bind(u, "DeleteAppContainerProfile", HRESULT, LPCWSTR)
    # user32: this process's window station and desktop (the sandbox spikes' session-0 grant, ``winsta.py``)
    ns.GetProcessWindowStation = bind(us, "GetProcessWindowStation", HANDLE)
    ns.GetThreadDesktop = bind(us, "GetThreadDesktop", HANDLE, DWORD)
    ns.GetUserObjectInformationW = bind(us, "GetUserObjectInformationW", BOOL, HANDLE, ctypes.c_int, PVOID, DWORD,
                                        POINTER(DWORD))
    ns.OpenWindowStationW = bind(us, "OpenWindowStationW", HANDLE, LPCWSTR, BOOL, DWORD)
    ns.OpenDesktopW = bind(us, "OpenDesktopW", HANDLE, LPCWSTR, DWORD, BOOL, DWORD)
    ns.CloseWindowStation = bind(us, "CloseWindowStation", BOOL, HANDLE)
    ns.CloseDesktop = bind(us, "CloseDesktop", BOOL, HANDLE)
    # crypt32: DPAPI (S5's blob of this user)
    ns.CryptProtectData = bind(c, "CryptProtectData", BOOL, POINTER(DATA_BLOB), LPCWSTR, POINTER(DATA_BLOB),
                               PVOID, PVOID, DWORD, POINTER(DATA_BLOB))
    _API = ns
    return ns


def last_error():  # pragma: no cover - Windows only
    return ctypes.get_last_error()


def check(ok, what):  # pragma: no cover - Windows only
    """Raise ``OSError(winerror)`` when a BOOL / handle result says the call failed."""
    if not ok:
        err = ctypes.get_last_error()
        raise ctypes.WinError(err, f"{what} failed (Win32 error {err})")
    return ok


def wide_string_at(ptr):  # pragma: no cover - Windows only
    """The text of a ``LocalAlloc``ed wide string, freed."""
    if not ptr:
        return None
    try:
        return ctypes.wstring_at(ptr)
    finally:
        api().LocalFree(ptr)


def sid_from_string(text):  # pragma: no cover - Windows only
    """A PSID (``LocalFree`` it with ``free_local``) from ``S-1-...``."""
    psid = PSID()
    check(api().ConvertStringSidToSidW(text, ctypes.byref(psid)), "ConvertStringSidToSidW")
    return psid


def free_local(ptr):  # pragma: no cover - Windows only
    if ptr:
        api().LocalFree(ptr)


class GUID(ctypes.Structure):
    _fields_ = [("Data1", DWORD), ("Data2", WORD), ("Data3", WORD), ("Data4", BYTE * 8)]


def guid(text):
    """A GUID structure from ``xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx``."""
    parts = text.strip("{}").split("-")
    tail = bytes.fromhex(parts[3] + parts[4])
    return GUID(int(parts[0], 16), int(parts[1], 16), int(parts[2], 16), (BYTE * 8)(*tail))


FOLDERID_DOCUMENTS = "FDD39AD0-238F-46AF-ADB4-6C85480369C7"
# The broker's own LocalAppData: an AppContainer child's explicit environment block must name it
# (``appcontainer.contained_env``; sandbox run 48867783949 failed every start with Win32 error 203 without it).
FOLDERID_LOCAL_APPDATA = "F1B32785-6FBA-4FCF-9D55-7B8E7F157091"


def known_folder(folder_id=FOLDERID_DOCUMENTS):  # pragma: no cover - Windows only
    """``SHGetKnownFolderPath`` (the user's Documents by default; a redirected folder answers its target)."""
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    ole32 = ctypes.WinDLL("ole32")
    shell32.SHGetKnownFolderPath.restype = HRESULT
    shell32.SHGetKnownFolderPath.argtypes = [ctypes.POINTER(GUID), DWORD, HANDLE, ctypes.POINTER(ctypes.c_void_p)]
    ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
    ptr = ctypes.c_void_p()
    hr = shell32.SHGetKnownFolderPath(ctypes.byref(guid(folder_id)), 0, None, ctypes.byref(ptr))
    try:
        if hr != 0:
            raise OSError(f"SHGetKnownFolderPath returned 0x{hr & 0xFFFFFFFF:08x}")
        return ctypes.wstring_at(ptr)
    finally:
        if ptr:
            ole32.CoTaskMemFree(ptr)


def session_id():  # pragma: no cover - Windows only
    """This process's session (``ProcessIdToSessionId``; 0 is the services session)."""
    w = api()
    out = DWORD(0)
    check(w.ProcessIdToSessionId(w.GetCurrentProcessId(), ctypes.byref(out)), "ProcessIdToSessionId")
    return int(out.value)


SE_GROUP_LOGON_ID = 0xC0000000


def token_groups_offset():
    """Where ``TOKEN_GROUPS.Groups`` starts: after the DWORD count, aligned for SID_AND_ATTRIBUTES (8 on
    x64). Pure, held by the tests."""
    size = ctypes.sizeof(DWORD)
    return size + (-size) % ctypes.alignment(SID_AND_ATTRIBUTES)


def logon_sid():  # pragma: no cover - Windows only
    """``S-1-5-5-x-y``: the logon SID of this process's token (the group whose attributes carry
    ``SE_GROUP_LOGON_ID``), or None. A window station and desktop grant it their rights."""
    w = api()
    token = HANDLE()
    check(w.OpenProcessToken(w.GetCurrentProcess(), 0x0008, ctypes.byref(token)), "OpenProcessToken")
    try:
        need = DWORD(0)
        w.GetTokenInformation(token, 2, None, 0, ctypes.byref(need))        # TokenGroups
        buf = ctypes.create_string_buffer(need.value)
        check(w.GetTokenInformation(token, 2, buf, need, ctypes.byref(need)), "GetTokenInformation")
        count = DWORD.from_buffer(buf).value
        groups = (SID_AND_ATTRIBUTES * count).from_buffer(buf, token_groups_offset())
        for group in groups:
            if group.Attributes & SE_GROUP_LOGON_ID == SE_GROUP_LOGON_ID:
                text = ctypes.c_void_p()
                check(w.ConvertSidToStringSidW(group.Sid, ctypes.byref(text)), "ConvertSidToStringSidW")
                return wide_string_at(text)
        return None
    finally:
        w.CloseHandle(token)


def current_user_sid():  # pragma: no cover - Windows only
    """``S-1-5-21-…`` of this process's token user."""
    w = api()
    token = HANDLE()
    check(w.OpenProcessToken(w.GetCurrentProcess(), 0x0008, ctypes.byref(token)), "OpenProcessToken")
    try:
        need = DWORD(0)
        w.GetTokenInformation(token, 1, None, 0, ctypes.byref(need))        # TokenUser
        buf = ctypes.create_string_buffer(need.value)
        check(w.GetTokenInformation(token, 1, buf, need, ctypes.byref(need)), "GetTokenInformation")
        sid = SID_AND_ATTRIBUTES.from_buffer(buf).Sid
        text = ctypes.c_void_p()
        check(w.ConvertSidToStringSidW(sid, ctypes.byref(text)), "ConvertSidToStringSidW")
        return wide_string_at(text)
    finally:
        w.CloseHandle(token)
