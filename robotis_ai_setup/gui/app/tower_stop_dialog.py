# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""„Stoppen" on the V1 under the camera tower asks first where the limp arm falls.

Spec 40 WP-GUISTOP, 52 §5.3 (c) and §6, owner decision D56 (c). Stopping the
environment de-energises the arm, and a V1 whose limp arm falls BACK falls
toward the camera tower. So on ``v1_studio`` with the tower kit (``tower_v1``)
the GUI reads the driver's verdict once before anything stops
(``docker_manager.read_tower_fall``): ``back``, or ``unknown`` (no answer),
shows this dialog with two buttons, „Abbrechen" (stops nothing) and „Trotzdem
stoppen" (the stop as today); ``forward`` or ``none`` (no arm container) stops
at once. Only ``back`` names the tower and shows the limp fall toward it,
rendered from the real V1 URDF (WP-ART's frames); ``unknown`` says that nobody
knows where the arm falls (``said_of``).
Every other robot type and the legacy camera never ask. Closing the window and
„Arme scannen" take the torque off too and ask the same way (X-C4;
``gui_app._ask_tower_fall_first``).

The dialog's texts are the Pi's (``TowerHint/towerHintCopy.js``), byte for
byte: both platforms say the same thing (``tests/test_gui_tower_stop.py``).

tkinter is imported inside :func:`ask` only, so the decisions and the texts
stay importable where Tk is absent (the deps-free test suites).
"""

import ctypes
import os
import sys

from .scene_split import PROFILE_TOWER, normalise_profile

# The robot type whose driver publishes the limp-fall verdict
# (== feetech_arm_node.ARM_PROFILE).
ARM_PROFILE = "v1_studio"
# read_tower_fall's answers that ask before the stop.
FALLS_THAT_ASK = ("back", "unknown")

# The dialog, byte-equal to towerHintCopy.js (TOWER_HINT_STOP_TITLE_DE,
# TOWER_HINT_STOP_DE, TOWER_STOP_UNKNOWN_DE, TOWER_CANCEL_DE, TOWER_STOP_ANYWAY_DE).
TITLE_DE = "Achtung: Beim Stoppen wird der Arm weich"
TEXT_DE = (
    "Beim Stoppen wird der Arm weich. Aus dieser Lage würde er nach hinten zum "
    "Kameraturm fallen. Fahre ihn zuerst auf der Startseite mit „Grundstellung "
    "erneut anfahren“ in die Grundstellung oder halte ihn beim Stoppen fest."
)
# A student holds the arm on the side the question names, so it names none that
# the robot did not name.
TEXT_UNKNOWN_DE = (
    "Beim Stoppen wird der Arm weich und fällt. Wohin, weiß EduBotics gerade "
    "nicht. Halte ihn beim Stoppen fest, keine Hand darunter."
)
CANCEL_DE = "Abbrechen"
STOP_ANYWAY_DE = "Trotzdem stoppen"
# The status bar and the Protokoll around it.
CHECKING_DE = "Vor dem Stoppen wird geprüft, wohin der Arm fällt …"
UNKNOWN_DE = (
    "[INFO] Wohin der Arm beim Stoppen fällt, konnte nicht gelesen werden — "
    "deshalb die Rückfrage."
)
CANCELLED_DE = "Stoppen abgebrochen — die Umgebung läuft weiter."
CLOSE_CANCELLED_DE = "Beenden abgebrochen — die Umgebung läuft weiter."
SCAN_CANCELLED_DE = "Scannen abgebrochen — die Umgebung läuft weiter."
# „Arme scannen" while an environment with the arm runs, on every robot type
# (gui_app._confirm_arm_scan_closes_window; owner REL-Q1, warning only): the
# Pi's title, sentence and button word for word (ArmFalls/armFallsCopy.js
# SCAN_TITLE_DE, SCAN_DE, SCAN_ANYWAY_DE; tests/test_gui_arm_falls_warning.py),
# asked in this module's dialog without the picture.
SCAN_TITLE_DE = "Achtung: Beim Scannen wird der Arm weich"
SCAN_ANYWAY_DE = "Trotzdem scannen"
SCAN_FALLS_DE = (
    "Zum Scannen wird die Roboter-Umgebung gestoppt: Die Motoren werden "
    "abgeschaltet und der Arm fällt. Halte ihn fest oder lege ihn vorher ab, "
    "keine Hand darunter."
)
# A stop that failed or ran out of time („Stoppen", the window's close button, a
# scan, the launch): the containers, and with them the arm's torque, can still
# be on. Said by stop_failed_de.
STOP_FAILED_DE = "Die Umgebung konnte nicht vollständig gestoppt werden."
ARM_STILL_ON_DE = (
    "Der Arm kann noch unter Strom stehen: Halte ihn fest und schalte sein "
    "Netzteil aus."
)


def stop_failed_de(cloud_only):
    """What a failed stop is reported as; a session started cloud-only has no arm."""
    return STOP_FAILED_DE if cloud_only else f"{STOP_FAILED_DE} {ARM_STILL_ON_DE}"


DIALOG_FAILED_DE = (
    "[WARNUNG] Die Rückfrage vor dem Stoppen konnte nicht angezeigt werden — "
    "die Umgebung wird trotzdem gestoppt."
)

# WP-ART's limp-fall frames (320 x 236 RGBA), shipped by build.spec's
# ('assets', 'assets'): 0-11 fall back from the observation pose, 12-23 fall
# forward from HOME; the last one is the safe pose.
FRAME_DIR = "v1_tower_hint"
FRAME_FILES = tuple(f"fall-{index:02d}.png" for index in range(24))
SAFE_FRAME = len(FRAME_FILES) - 1
# The Pi's 4.8 s loop (towerHint.css): the first frame held 10 %, 23 equal
# steps over 62 %, the last frame held 28 %.
_HOLD_FIRST_MS = 480
_HOLD_LAST_MS = 1344
_STEP_MS = round((4800 - _HOLD_FIRST_MS - _HOLD_LAST_MS) / SAFE_FRAME)
FRAME_DELAYS_MS = ((_HOLD_FIRST_MS + _STEP_MS,) + (_STEP_MS,) * (SAFE_FRAME - 1)
                   + (_HOLD_LAST_MS,))

# Windows' „Animationen in Windows anzeigen", which WebView2 reads as
# prefers-reduced-motion.
SPI_GETCLIENTAREAANIMATION = 0x1042
# theme.FONT_FAMILY; theme imports tkinter at module top, so it is not imported here.
_TITLE_FONT = ("Segoe UI", 12, "bold")
_WRAP_PX = 420


def applies(robot_type, scene_profile) -> bool:
    """Whether „Stoppen" reads the limp-fall verdict first: the V1 with the
    tower kit only."""
    return robot_type == ARM_PROFILE and normalise_profile(scene_profile) == PROFILE_TOWER


def asks_first(fall) -> bool:
    """Whether ``fall`` (``docker_manager.read_tower_fall``) asks before the stop."""
    return fall in FALLS_THAT_ASK


def said_of(fall) -> dict:
    """What ``ask`` says and shows for ``fall``: the tower only when the robot said ``back``."""
    back = fall == "back"
    return {"text": TEXT_DE if back else TEXT_UNKNOWN_DE, "picture": back}


def frame_paths() -> list:
    """The frames' absolute paths, in the source tree and in the frozen exe
    (``sys._MEIPASS``), as ``gui_app._asset_path`` resolves an asset."""
    base = getattr(sys, "_MEIPASS", None) or os.path.dirname(
        os.path.dirname(os.path.abspath(__file__)))
    return [os.path.join(base, "assets", FRAME_DIR, name) for name in FRAME_FILES]


def animations_enabled() -> bool:
    """Whether Windows shows animations. Off: the dialog shows the safe frame
    still, as the Pi's page does under prefers-reduced-motion. Another OS or a
    setting that cannot be read animates."""
    if sys.platform != "win32":
        return True
    try:
        enabled = ctypes.c_int(1)
        if not ctypes.windll.user32.SystemParametersInfoW(
                SPI_GETCLIENTAREAANIMATION, 0, ctypes.byref(enabled), 0):
            return True
        return bool(enabled.value)
    except Exception:  # noqa: BLE001 — a setting nobody can read animates
        return True


def _load_frames(tk):
    """Every frame as a PhotoImage, or ``[]`` when one cannot be read (the
    dialog then shows its text and buttons only)."""
    try:
        return [tk.PhotoImage(file=path) for path in frame_paths()]
    except (tk.TclError, OSError):
        return []


def ask(parent, title=TITLE_DE, text=TEXT_DE, confirm=STOP_ANYWAY_DE, picture=True) -> bool:
    """Ask over ``parent`` and wait for the answer: True for ``confirm`` („Trotzdem
    stoppen"), False for „Abbrechen", the window's close button or Esc. Modal
    (a local grab), on the Tk main thread; „Abbrechen" has the focus. Without
    ``picture`` it is the question before any press that takes the arm's torque
    off (the scan's)."""
    import tkinter as tk
    from tkinter import ttk

    answer = []
    timer = []
    win = tk.Toplevel(parent)
    win.title(title)
    win.transient(parent)
    win.resizable(False, False)

    def close(stop):
        if not answer:
            answer.append(stop)
        if timer:
            win.after_cancel(timer[-1])
        win.destroy()

    body = ttk.Frame(win, padding=16)
    body.pack(fill=tk.BOTH, expand=True)
    frames = _load_frames(tk) if picture else []
    if frames:
        animate = animations_enabled()
        picture = ttk.Label(body, image=frames[0 if animate else SAFE_FRAME])
        picture.images = frames  # a PhotoImage nobody references is blanked
        picture.pack(pady=(0, 8))
        if animate:
            shown = [0]

            def step():
                shown[0] = (shown[0] + 1) % len(frames)
                picture.configure(image=frames[shown[0]])
                timer.append(win.after(FRAME_DELAYS_MS[shown[0]], step))

            timer.append(win.after(FRAME_DELAYS_MS[0], step))
    ttk.Label(body, text=title, font=_TITLE_FONT, wraplength=_WRAP_PX).pack(pady=(0, 6))
    ttk.Label(body, text=text, wraplength=_WRAP_PX, justify=tk.LEFT).pack(pady=(0, 12))
    buttons = ttk.Frame(body)
    buttons.pack()
    cancel = ttk.Button(buttons, text=CANCEL_DE, command=lambda: close(False))
    cancel.pack(side=tk.LEFT, padx=5)
    ttk.Button(buttons, text=confirm, style="Danger.TButton",
               command=lambda: close(True)).pack(side=tk.LEFT, padx=5)
    win.protocol("WM_DELETE_WINDOW", lambda: close(False))
    win.bind("<Escape>", lambda _event: close(False))

    win.update_idletasks()
    x = parent.winfo_rootx() + (parent.winfo_width() - win.winfo_reqwidth()) // 2
    y = parent.winfo_rooty() + (parent.winfo_height() - win.winfo_reqheight()) // 2
    win.geometry(f"+{max(x, 0)}+{max(y, 0)}")
    try:
        win.grab_set()
    except tk.TclError:
        pass
    cancel.focus_set()
    parent.wait_window(win)
    return bool(answer and answer[0])
