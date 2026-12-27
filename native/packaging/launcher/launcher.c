/* Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 *
 * EduBotics.exe, what the icon starts (spec C, C7-01). Beside it lie the versions of the app, app-<name>\, and current.txt, one line: the
 * <name> of the one that starts. The installer alone writes that line, after the version in it has tested itself on this PC, so there is
 * nothing to choose here and no way back to look for.
 *
 *     EduBotics.exe                    the app. It waits for it: 0 and 3 have said what there was to say (edubotics_host/__main__.py), every other
 *                                      code is an end nobody spoke of, and then it asks whether to open it again. Never without the click.
 *     EduBotics.exe --selftest [...]   edubotics_host/selftest.py with what follows; its output and its exit code
 *     EduBotics.exe --pruefen          the same for a person: what it says is shown as a text that can be sent on
 *
 * Nothing but Windows' own libraries: this program has to run where the app does not. handed_on.h holds the names and the German. */

#define UNICODE
#define _UNICODE
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <shellapi.h>
#include <shobjidl.h>
#include <strsafe.h>
#include "handed_on.h"

#define ROOM 1024                       /* the installer's folder lies in Program Files or below a profile: 260 at the most */
#define EXIT_SAID 0
#define EXIT_NO_WINDOW 3
#define EXIT_NOTHING_TO_START 4         /* of ours, for --selftest */
#define REPORT L"EduBotics-Prüfung.txt"
#define A_LIBRARY_IS_GONE 0xC0000135u   /* NTSTATUS, STATUS_DLL_NOT_FOUND: the program began and Windows could not go on */
#define A_LIBRARY_IS_BROKEN 0xC000007Bu /* STATUS_INVALID_IMAGE_FORMAT */

static int say(const wchar_t *text, UINT kind)
{
    return MessageBoxW(NULL, text, APP_NAME, kind | MB_SETFOREGROUND);
}

/* The folder of this program, with its last backslash. */
static BOOL own_folder(wchar_t *folder)
{
    DWORD length = GetModuleFileNameW(NULL, folder, ROOM);
    if (length == 0 || length >= ROOM) return FALSE;
    while (length > 0 && folder[length - 1] != L'\\') length--;
    folder[length] = 0;
    return length > 0;
}

/* app-<name> out of current.txt. A name is made of digits, dots and small letters: no path can be written with it. */
static BOOL current_app(wchar_t *app)
{
    wchar_t path[ROOM];
    char name[33];
    DWORD length = 0;
    HANDLE file;
    size_t end;

    if (!own_folder(app) || FAILED(StringCchCopyW(path, ROOM, app)) || FAILED(StringCchCatW(path, ROOM, L"current.txt"))) return FALSE;
    file = CreateFileW(path, GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE, NULL, OPEN_EXISTING, 0, NULL);
    if (file == INVALID_HANDLE_VALUE) return FALSE;
    if (!ReadFile(file, name, sizeof name - 1, &length, NULL)) length = 0;
    CloseHandle(file);
    name[length] = 0;
    for (end = 0; (name[end] >= '0' && name[end] <= '9') || (name[end] >= 'a' && name[end] <= 'z') || name[end] == '.'; end++) {}
    if (end == 0 || (name[end] != 0 && name[end] != '\r' && name[end] != '\n')) return FALSE;
    name[end] = 0;
    return SUCCEEDED(StringCchPrintfW(app + lstrlenW(app), ROOM - (size_t)lstrlenW(app), L"app-%hs", name));
}

/* Starts a module of the app and waits for its end: Windows' error, or 0 and the exit code. output: for what it prints, or NULL. */
static DWORD run(const wchar_t *app, const wchar_t *python, const wchar_t *module_and_more, HANDLE output, DWORD *code)
{
    static wchar_t program[ROOM], line[32768];
    STARTUPINFOW how = {0};
    PROCESS_INFORMATION child;
    DWORD error;

    if (FAILED(StringCchPrintfW(program, ROOM, L"%s\\python\\%s", app, python))) return ERROR_FILENAME_EXCED_RANGE;
    if (FAILED(StringCchPrintfW(line, ARRAYSIZE(line), L"\"%s\" -X utf8 -I -m %s", program, module_and_more))) return ERROR_FILENAME_EXCED_RANGE;
    how.cb = sizeof how;
    if (output != NULL) {
        how.dwFlags = STARTF_USESTDHANDLES;
        how.hStdOutput = how.hStdError = output;
    }
    if (!CreateProcessW(program, line, NULL, NULL, output != NULL, CREATE_NO_WINDOW, NULL, NULL, &how, &child)) {
        error = GetLastError();
        return error != 0 ? error : ERROR_GEN_FAILURE;
    }
    AllowSetForegroundWindow(child.dwProcessId);            /* the click was ours, and the window is its */
    CloseHandle(child.hThread);
    WaitForSingleObject(child.hProcess, INFINITE);
    if (!GetExitCodeProcess(child.hProcess, code)) *code = ERROR_GEN_FAILURE;
    CloseHandle(child.hProcess);
    return *code == A_LIBRARY_IS_GONE || *code == A_LIBRARY_IS_BROKEN ? ERROR_MOD_NOT_FOUND : 0;
}

static const wchar_t *why_not(DWORD error)
{
    return error == ERROR_ACCESS_DISABLED_BY_POLICY || error == ERROR_SYSTEM_INTEGRITY_POLICY_VIOLATION ? POLICY_BLOCK_DE : APP_GONE_DE;
}

static int start_the_app(void)
{
    wchar_t app[ROOM];
    DWORD code = EXIT_NOTHING_TO_START, error;              /* run() always sets it; were it not so, the box would ask */

    for (;;) {                                               /* current.txt anew each time: an update may have come meanwhile */
        error = current_app(app) ? run(app, L"pythonw.exe", L"edubotics_host", NULL, &code) : ERROR_FILE_NOT_FOUND;
        if (error != 0) {
            say(why_not(error), MB_OK | MB_ICONERROR);
            return EXIT_NOTHING_TO_START;
        }
        if (code == EXIT_SAID || code == EXIT_NO_WINDOW) return 0;
        if (GetSystemMetrics(SM_SHUTTINGDOWN)) return 0;     /* a logoff ends the app as it likes, and nobody reads a box */
        if (say(VANISHED_DE, MB_YESNO | MB_ICONWARNING) != IDYES) return 0;
    }
}

/* Windows' error, or 0 and the self-test's own exit code. */
static DWORD self_test(const wchar_t *more, HANDLE output, DWORD *code)
{
    static wchar_t line[ROOM];
    wchar_t app[ROOM];

    *code = EXIT_NOTHING_TO_START;
    if (FAILED(StringCchPrintfW(line, ROOM, L"edubotics_host.selftest %s", more))) return ERROR_FILENAME_EXCED_RANGE;
    return current_app(app) ? run(app, L"python.exe", line, output, code) : ERROR_FILE_NOT_FOUND;
}

static int test_for_a_person(void)
{
    wchar_t path[ROOM];
    SECURITY_ATTRIBUTES handed_down = {sizeof handed_down, NULL, TRUE};
    HANDLE file;
    DWORD code, error;

    if (say(CHECK_BEGINS_DE, MB_OKCANCEL | MB_ICONINFORMATION) != IDOK) return 0;
    if (GetTempPathW(ROOM, path) == 0 || FAILED(StringCchCatW(path, ROOM, REPORT))) return EXIT_NOTHING_TO_START;
    file = CreateFileW(path, GENERIC_WRITE, FILE_SHARE_READ, &handed_down, CREATE_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
    if (file == INVALID_HANDLE_VALUE) return EXIT_NOTHING_TO_START;
    error = self_test(L"", file, &code);
    CloseHandle(file);
    if (error != 0) say(why_not(error), MB_OK | MB_ICONERROR);
    else ShellExecuteW(NULL, L"open", L"notepad.exe", path, NULL, SW_SHOWNORMAL);
    return (int)code;
}

int WINAPI wWinMain(HINSTANCE instance, HINSTANCE before, PWSTR arguments, int show)
{
    wchar_t windows[ROOM];

    (void)instance; (void)before; (void)show;
    SetCurrentProcessExplicitAppUserModelID(APP_ID);         /* the app's own: one button in the taskbar */
    if (GetSystemDirectoryW(windows, ROOM)) SetCurrentDirectoryW(windows);        /* or its folder could not be deleted while this runs */
    SetErrorMode(SEM_FAILCRITICALERRORS);                    /* the app has it too then: no box of Windows' own that holds a program nobody sees */
    if (wcscmp(arguments, L"--pruefen") == 0) return test_for_a_person();
    if (wcsncmp(arguments, L"--selftest", 10) == 0 && (arguments[10] == 0 || arguments[10] == L' ')) {
        HANDLE output = GetStdHandle(STD_OUTPUT_HANDLE);
        DWORD code;
        self_test(arguments + 10, output == INVALID_HANDLE_VALUE ? NULL : output, &code);
        return (int)code;
    }
    return start_the_app();
}
