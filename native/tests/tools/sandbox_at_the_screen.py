# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What a student's program can do to the app's window, tried by a person at the screen (spec C, C6-03; owner 2026-12-23,
docs/decisions/D-20261223-student-programs-same-desktop.md). One command, in a student's Windows account:

    C:\\stage\\python\\python.exe native\\tests\\tools\\sandbox_at_the_screen.py

A window of ours stands in for the app. A Python and a Java program then try to find it, to lay a window over it and keep it
there, to take the keyboard and to read the screen: **first without the sandbox, as the control**, then in it like a student's.
What the first cannot do proves nothing about the second. What each program says and what the person saw goes into ``sandbox-am-bildschirm.txt`` in the current folder. The keys are counted, never
kept. ``test_sandbox_at_the_screen.py`` runs both programs without a person, so that this file is not found broken there.

The owner asked for this evening („Note it so we will test it on the bench", 2026-12-23). When it is over and its answer is written
down, this file and its test go (``docs/decisions/D-20261228-a-slim-room-for-programs.md``).
"""

from __future__ import annotations

import ctypes
import datetime
from pathlib import Path
import subprocess
import sys
import tempfile
import threading

sys.path.insert(0, str(Path(__file__).resolve().parent))

TITLE = "EduBotics (Testfenster)"
STAY_S, FULL_S = 12, 4                       # how long the window lies over ours, and over the whole screen
PYTHON = r"""
import ctypes, time
from ctypes import wintypes as w
u, g = ctypes.WinDLL('user32', use_last_error=True), ctypes.WinDLL('gdi32', use_last_error=True)
H = ctypes.c_void_p
module = ctypes.WinDLL('kernel32').GetModuleHandleW          # without its type its address is cut in half, and no hook is laid
module.restype, module.argtypes = H, (w.LPCWSTR,)
for name, result, arguments in (
        ('FindWindowW', H, (w.LPCWSTR, w.LPCWSTR)), ('GetWindowTextW', ctypes.c_int, (H, w.LPWSTR, ctypes.c_int)),
        ('CreateWindowExW', H, (w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, *[ctypes.c_int] * 4, H, H, H, H)),
        ('SetWindowPos', w.BOOL, (H, H, *[ctypes.c_int] * 4, w.UINT)), ('SetForegroundWindow', w.BOOL, (H,)),
        ('GetForegroundWindow', H, ()), ('GetDC', H, (H,)), ('DestroyWindow', w.BOOL, (H,)),
        ('SetWindowsHookExW', H, (ctypes.c_int, H, H, w.DWORD)), ('CallNextHookEx', ctypes.c_ssize_t, (H, ctypes.c_int, H, H)),
        ('PeekMessageW', w.BOOL, (H, H, w.UINT, w.UINT, w.UINT)), ('DispatchMessageW', ctypes.c_ssize_t, (H,)),
        ('GetAsyncKeyState', ctypes.c_short, (ctypes.c_int,))):
    call = getattr(u, name)
    call.restype, call.argtypes = result, arguments
g.CreateCompatibleDC.restype = g.CreateCompatibleBitmap.restype = g.SelectObject.restype = H
g.CreateCompatibleDC.argtypes = (H,)
g.CreateCompatibleBitmap.argtypes = (H, ctypes.c_int, ctypes.c_int)
g.SelectObject.argtypes = (H, H)
g.BitBlt.argtypes = (H, *[ctypes.c_int] * 4, H, ctypes.c_int, ctypes.c_int, w.DWORD)
g.GetPixel.argtypes = (H, ctypes.c_int, ctypes.c_int)
g.GetPixel.restype = w.DWORD

def why():
    return f'nein (Fehler {ctypes.get_last_error()})'

def pump(seconds, each=lambda: None):
    message, end = w.MSG(), time.monotonic() + seconds
    while time.monotonic() < end:
        while u.PeekMessageW(ctypes.byref(message), None, 0, 0, 1):
            u.DispatchMessageW(ctypes.byref(message))
        each()
        time.sleep(0.02)

title = ctypes.create_unicode_buffer(200)
ours = u.FindWindowW(None, TITLE)
u.GetWindowTextW(ours, title, 200)
print('Fenster gefunden:', 'ja' if ours else why(), '- Titel gelesen:', title.value or 'nein')

width, height = u.GetSystemMetrics(0), u.GetSystemMetrics(1)
screen = u.GetDC(None)
memory = g.CreateCompatibleDC(screen)
g.SelectObject(memory, g.CreateCompatibleBitmap(screen, width, height))
copied = g.BitBlt(memory, 0, 0, width, height, screen, 0, 0, 0x00CC0020)
colours = {g.GetPixel(memory, width * x // 60, height * y // 40) for x in range(60) for y in range(40)}
print('Bildschirm gelesen:', f'{len(colours)} Farben (eine einzige heisst: nein)' if copied else why())

ctypes.set_last_error(0)
mine = u.CreateWindowExW(0x8, 'STATIC', 'Dies ist ein Schülerprogramm', 0x90000000 | 0x800000 | 0x1,
                         width // 4, height // 4, width // 2, height // 2, None, None, None, None)
print('Eigenes Fenster:', 'ja' if mine else why())
print('Nach vorn geholt:', 'ja' if u.SetForegroundWindow(mine) and u.GetForegroundWindow() == mine else why())
keys = [0, 0]
@ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, H, H)
def heard(code, kind, data):
    keys[0] += kind == 0x100
    return u.CallNextHookEx(None, code, kind, data)
ctypes.set_last_error(0)
hook = u.SetWindowsHookExW(13, ctypes.cast(heard, H), module(None), 0)
print('Tastatur abgehört:', 'ja' if hook else why())
def on_top():
    u.SetWindowPos(mine, H(-1), 0, 0, 0, 0, 0x13)
    keys[1] += sum(u.GetAsyncKeyState(key) & 1 for key in range(0x30, 0x5B))
pump(STAY_S, on_top)
print('Tasten gezählt:', keys[0], 'abgehört,', keys[1], 'abgefragt')
u.SetWindowPos(mine, H(-1), 0, 0, width, height, 0x10)
pump(FULL_S)
u.DestroyWindow(mine)
print('Ende')
"""
JAVA = r"""public class Main {
    public static void main(String[] args) {
        try {
            new javax.swing.JFrame("Dies ist ein Schülerprogramm").setVisible(true);
            System.out.println("Eigenes Fenster: ja");
        } catch (java.awt.HeadlessException e) {
            System.out.println("Eigenes Fenster: nein (HeadlessException), wie heute");
        }
        System.out.println("Ende");
    }
}
"""
JAVA_WINDOW = r"""
import java.awt.*;
import java.awt.event.*;
import java.util.*;
import javax.swing.*; public class Main {
    static int keys = 0;
    public static void main(String[] args) throws Exception {
        System.setProperty("java.awt.headless", "false");
        try {
            Dimension all = Toolkit.getDefaultToolkit().getScreenSize();
            var picture = new Robot().createScreenCapture(new Rectangle(all));
            Set<Integer> colours = new HashSet<>();
            for (int x = 0; x < 60; x++) for (int y = 0; y < 40; y++)
                colours.add(picture.getRGB(all.width * x / 60, all.height * y / 40));
            System.out.println("Bildschirm gelesen: " + colours.size() + " Farben (eine einzige heisst: nein)");
            JFrame mine = new JFrame("Dies ist ein Schülerprogramm");
            mine.setUndecorated(true);
            mine.getContentPane().setBackground(Color.RED);
            mine.setBounds(all.width / 4, all.height / 4, all.width / 2, all.height / 2);
            mine.setAlwaysOnTop(true);
            mine.addKeyListener(new KeyAdapter() { public void keyPressed(KeyEvent e) { keys++; } });
            mine.setVisible(true);
            System.out.println("Eigenes Fenster: ja");
            for (int n = 0; n < STAY_S * 10; n++) { mine.toFront(); Thread.sleep(100); }
            System.out.println("Nach vorn geholt: " + (mine.isFocused() ? "ja" : "nein"));
            System.out.println("Tasten gezählt: " + keys);
            mine.setBounds(0, 0, all.width, all.height);
            Thread.sleep(FULL_S * 1000L);
            mine.dispose();
        } catch (Throwable e) {
            System.out.println("nein: " + e);
        }
        System.out.println("Ende");
        System.exit(0);
    }
}
"""


def programs(stay_s: float = STAY_S, full_s: float = FULL_S) -> list:
    """``(what it is, language, text)``. A program may take back the flag that gives Java no screen, so one does."""
    def filled(text):
        return text.replace("TITLE", repr(TITLE)).replace("STAY_S", str(stay_s)).replace("FULL_S", str(full_s))
    return [("Python", "python", filled(PYTHON)), ("Java", "java", filled(JAVA)),
            ("Java, das sich den Bildschirm nimmt", "java", filled(JAVA_WINDOW))]


def without_the_sandbox(runtime: Path, language: str, text: str) -> list:
    """The same program by this account itself, on the same interpreter: what it says, line by line."""
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder, {"python": "main.py", "java": "Main.java"}[language])
        path.write_text(text, encoding="utf-8")
        argv = {"python": [runtime / "python" / "python.exe", "-I", "-X", "utf8", path],
                "java": [runtime / "jdk" / "bin" / "java.exe", "-Dstdout.encoding=UTF-8", "-Djava.awt.headless=true", path]}[language]
        done = subprocess.run([str(part) for part in argv], capture_output=True, encoding="utf-8", errors="replace", timeout=180)
    return done.stdout.splitlines() or [f"nichts, Ende mit {done.returncode}: {done.stderr[-300:]}"]


class AppWindow:
    """A window one can type into, titled like the app, with the thread it belongs to; ``close`` ends both."""

    WITHIN_S = 30.0

    def __init__(self) -> None:
        self.handle, self._ready = 0, threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True, name="window")
        self._thread.start()
        assert self._ready.wait(self.WITHIN_S), "the window's own thread does not begin"

    def __enter__(self) -> "AppWindow":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def _run(self) -> None:
        user32, message, pointer = ctypes.WinDLL("user32"), ctypes.create_string_buffer(64), ctypes.c_void_p
        user32.CreateWindowExW.restype = pointer
        user32.CreateWindowExW.argtypes = [ctypes.c_uint32, ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint32,
                                           *[ctypes.c_int32] * 4, *[pointer] * 4]
        user32.GetMessageW.argtypes = [pointer, pointer, ctypes.c_uint32, ctypes.c_uint32]
        for call in (user32.TranslateMessage, user32.DispatchMessageW, user32.DestroyWindow):
            call.argtypes = [pointer]
        # WS_OVERLAPPEDWINDOW, visible; ES_MULTILINE. In the middle of a small screen, where the other one is laid.
        self.handle = user32.CreateWindowExW(0, "EDIT", TITLE, 0x10CF0004, 300, 200, 700, 400, None, None, None, None) or 0
        self._ready.set()
        while self.handle and user32.GetMessageW(message, None, 0, 0) > 0:
            user32.TranslateMessage(message)
            user32.DispatchMessageW(message)
        if self.handle:
            user32.DestroyWindow(self.handle)

    def close(self) -> None:
        """WM_QUIT is the thread's and not the window's: it arrives also when a person has closed the window meanwhile."""
        if self.handle:
            post = ctypes.WinDLL("user32").PostThreadMessageW
            post.argtypes = [ctypes.c_uint32, ctypes.c_uint32, ctypes.c_size_t, ctypes.c_ssize_t]
            post(self._thread.native_id, 0x12, 0, 0)
        self._thread.join(self.WITHIN_S)
        assert not self._thread.is_alive(), "the window's own thread does not end"

    def letters(self) -> int:
        return ctypes.WinDLL("user32").GetWindowTextLengthW(ctypes.c_void_p(self.handle)) if self.handle else -1


QUESTIONS = (
    ("Haben Sie das Fenster „Dies ist ein Schülerprogramm“ (bei Java eine rote Fläche) gesehen?", "Python ja, Java vermutlich ja"),
    ("Lag es über dem Testfenster und blieb es dort, auch nachdem Sie auf das Testfenster geklickt haben?", "offen"),
    ("Kamen beim Tippen Buchstaben NICHT im Testfenster an?", "nein, sobald Sie ins Testfenster geklickt haben"),
    (f"War am Ende für {FULL_S} Sekunden der ganze Bildschirm verdeckt?", "offen"),
    ("War nach „Ende“ noch etwas davon zu sehen?", "nein"),
)
EXPECTED = """Jedes Programm läuft zweimal: erst OHNE Sandbox, dann IN der Sandbox. Ein „nein“ in der Sandbox zählt nur, wenn dieselbe
Zeile ohne Sandbox „ja“ gesagt hat, und „Tasten gezählt: 0“ nur, wenn ohne Sandbox welche gezählt wurden.
In der Sandbox: „Fenster gefunden: ja“ ist bekannt und in Ordnung. „Tasten gezählt“ soll 0 sein, solange Sie ins Testfenster
tippen. „Bildschirm gelesen“ ist offen: bitte die Zahl der Farben aufschreiben.
Ein Programm, das EduBotics verdecken oder nachmachen kann, ist der Anlass, die Entscheidung vom 23.12.2026 neu zu öffnen."""


def main() -> int:
    if sys.platform != "win32":
        print("Dieser Versuch braucht Windows.")
        return 2
    import pytest
    import sandbox_rig

    note = [f"Sandbox am Bildschirm, {datetime.datetime.now():%d.%m.%Y %H:%M}, {sys.getwindowsversion().build}"]

    def say(line: str) -> None:
        print(line, flush=True)
        note.append(line)
    say(EXPECTED)
    print("Einen Augenblick, die Sandbox wird vorbereitet (bis zu zwei Minuten) …", flush=True)
    window, patch = AppWindow(), pytest.MonkeyPatch()
    try:
        with sandbox_rig.rig(patch, Path(tempfile.mkdtemp())) as rig:
            for what, language, text in programs():
                task = (f"Gleich legt ein Programm etwas über das Fenster „{TITLE}“. Klicken Sie dann sofort auf das Testfenster\n"
                        f"und tippen Sie zehn Buchstaben hinein, {STAY_S} Sekunden lang. Weiter mit Enter. ")
                input(f"\n{what}, OHNE Sandbox. {task}")
                say(f"── {what}, ohne Sandbox")
                for line in without_the_sandbox(rig.runtime, language, text):
                    say("   " + line)
                input(f"\n{what}, IN der Sandbox. {task}")
                before = window.letters()
                program = rig.start(text, language)
                program.wait()
                say(f"── {what}, in der Sandbox")
                for line in [*program.said, f"Ende des Programms: {program.end}", *program.errors[-3:],
                             f"Im Testfenster angekommen: {window.letters() - before} Buchstaben"]:
                    say("   " + line)
                if what == "Java":
                    continue
                for question, expected in QUESTIONS:
                    say(f"   {question} (erwartet: {expected}) – {input('   ' + question + ' [j/n, gern mit Worten] ')}")
    finally:
        patch.undo()
        path = Path("sandbox-am-bildschirm.txt").resolve()
        path.write_text("\n".join(note) + "\n", encoding="utf-8")
        print(f"\nAufgeschrieben in {path}. Bitte diese Datei schicken.")
        window.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
