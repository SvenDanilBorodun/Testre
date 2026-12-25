# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What the window itself says to a student (spec C, C4-12), in German: its own panels, and the boxes for when there is no window.
What the page says of the same moment is said here word for word (``test_host_session.py``)."""

from __future__ import annotations

APP_DE = "EduBotics"
_ASK_THE_IT = "Bitte EduBotics neu installieren oder die IT ansprechen."
_NOT_STARTED = "EduBotics konnte nicht gestartet werden"

# What is so of the robot, below every panel (``machine.Machine.robot``). No panel says anything of it itself: what one says can be
# read an hour later, when it is not so any more.
ROBOT_DE = {
    "nothing": "",
    "runs": "Nur die Anzeige fehlt gerade: Läuft der Roboter, dann läuft er weiter. Steht der Arm unter Strom, keine Hand darunter. Soll er "
            "anhalten, schließe dieses Fenster.",
    "alone": "Steht der Roboterarm unter Strom, kann er jederzeit weich werden: Halte ihn fest oder lege ihn ab, keine Hand darunter.",
}

# ``machine.Screen.name``: the line above, and what is said below it. ``{}`` is the screen's detail.
PANELS_DE = {
    "starting": ("EduBotics wird gestartet …", ""),
    "still looking": ("EduBotics wird gestartet …", "Der Start dauert ungewöhnlich lange: Der Ordner von EduBotics antwortet noch nicht. Bitte "
                      "warten. Hilft das nicht, bitte den PC neu starten."),
    "late": ("EduBotics wird gestartet …", "Der Start dauert ungewöhnlich lange. Er läuft weiter: Du kannst warten oder es noch "
             "einmal versuchen."),
    "last one": ("EduBotics wird gleich gestartet …", "Die letzte Sitzung wird noch beendet, eine laufende Aufnahme wird vorher noch "
                 "gespeichert. Das kann bis zu zwei Minuten dauern. Bitte warten."),
    "port taken": (_NOT_STARTED, "Der Anschluss {} dieser App ist belegt (von einem anderen Programm oder einem anderen "
                   "Windows-Konto). Mit einem neuen Anschluss gehen die Anmeldung und lokale Entwürfe in diesem Fenster verloren."),
    "crashed": ("EduBotics startet neu …", "EduBotics hat sich unerwartet beendet."),
    "keeps ending": (_NOT_STARTED, "EduBotics hat sich mehrmals hintereinander beendet. Hilft „Erneut versuchen“ nicht, bitte den PC neu "
                     "starten."),
    "cannot start": (_NOT_STARTED, "Ein Teil von EduBotics fehlt oder ist beschädigt. " + _ASK_THE_IT),
    "blocked": (_NOT_STARTED, "Windows hat ein Programm von EduBotics nicht gestartet. Vielleicht blockiert es eine Schutzsoftware. "
                "Bitte die IT ansprechen."),
    "sentence": (_NOT_STARTED, "{}"),
    "stuck": ("EduBotics antwortet nicht", "Ein Teil von EduBotics lässt sich nicht beenden. Bitte den PC neu starten."),
    "reopening": ("Das Fenster von EduBotics wird neu geöffnet …", ""),
    "page keeps breaking": ("Die Seite von EduBotics lässt sich nicht zeigen", "Bitte noch einmal versuchen."),
    "station silent": ("EduBotics antwortet nicht", "„Erneut versuchen“ beendet EduBotics und startet es neu. Eine laufende Aufnahme wird "
                       "vorher gespeichert, wenn das noch geht."),
    "ending": ("EduBotics wird neu gestartet …", "Die letzte Sitzung wird noch beendet, eine laufende Aufnahme wird vorher gespeichert, wenn "
               "das noch geht. Das kann bis zu zwei Minuten dauern."),
    "close question": ("EduBotics beenden?", "Die Seite antwortet gerade nicht. Beim Schließen wird die Roboter-Umgebung beendet, "
                       "eine laufende Aufnahme wird vorher noch gespeichert. Danach hält niemand mehr den Arm: Steht er unter Strom, "
                       "können sich seine Motoren jederzeit abschalten, dann fällt er. Halte ihn fest oder lege ihn vorher ab, keine "
                       "Hand darunter."),
    "arm question": ("Achtung: Der Arm kann weich werden", "Der Roboterarm steht vielleicht noch unter Strom. Seine Motoren können sich "
                     "jederzeit abschalten, dann fällt er. Halte ihn fest oder lege ihn vorher ab, keine Hand darunter."),
    "closing": ("EduBotics wird beendet", "Eine laufende Aufnahme wird vorher noch gespeichert. Das kann bis zu zwei Minuten dauern. "
                "Danach schließt sich dieses Fenster von selbst."),
    "closing silent": ("EduBotics wird beendet", "Eine laufende Aufnahme wird vorher gespeichert, wenn das noch geht. Das kann bis zu zwei Minuten "
                       "dauern. Danach schließt sich dieses Fenster von selbst."),
    "closing soon": ("EduBotics wird beendet", ""),
    "webview2 missing": (_NOT_STARTED, "EduBotics braucht die „Microsoft Edge WebView2 Runtime“. Sie fehlt auf diesem PC oder ist "
                         "gesperrt. Bitte die IT bitten, sie zu installieren."),
    "webview2 too old": (_NOT_STARTED, "Die „Microsoft Edge WebView2 Runtime“ auf diesem PC ist zu alt. Bitte die IT bitten, sie zu "
                         "aktualisieren."),
    "webview2 silent": (_NOT_STARTED, "Die „Microsoft Edge WebView2 Runtime“ auf diesem PC antwortet nicht. Bitte noch einmal versuchen. "
                        "Hilft das nicht, bitte den PC neu starten."),
    "webview2 folder": (_NOT_STARTED, "Der Ordner für die Daten des Fensters lässt sich nicht benutzen. Bitte prüfen, ob auf diesem PC "
                        "noch Speicherplatz frei ist. Hilft „Erneut versuchen“ nicht, bitte die IT ansprechen."),
    "unlocked": (_NOT_STARTED, "EduBotics kann das Fenster auf diesem PC nicht sicher öffnen. " + _ASK_THE_IT),
}
BUTTONS_DE = {                               # machine.RETRY, NEW_PORT, STAY, RELOAD, CLOSE
    "retry": "Erneut versuchen", "new port": "Mit neuem Anschluss starten", "stay": "Abbrechen", "reload": "Seite neu laden",
    "close": "Trotzdem schließen",
}

# Boxes of Windows: there is no window to say it in.
RUNS_HERE_DE = ("EduBotics läuft schon, antwortet aber gerade nicht. Bitte einen Moment warten und dann noch einmal auf das Symbol klicken. Hilft das "
                "nicht, bitte den PC neu starten.")
RUNS_ELSEWHERE_DE = ("EduBotics läuft unter diesem Windows-Konto schon, aber nicht in dieser Windows-Sitzung. Bitte dort weiterarbeiten "
                     "oder es dort zuerst schließen.")
STILL_RUNS_DE = ("Ein früherer Start von EduBotics läuft unter diesem Windows-Konto noch. Bitte ihn zuerst schließen oder den PC neu starten.")
NO_WINDOW_DE = "EduBotics kann auf diesem PC kein Fenster öffnen. " + _ASK_THE_IT
LINK_BLOCKED_DE = "Der Link konnte nicht geöffnet werden: {}"

# Windows shows it while a logoff waits for the app.
LOGOFF_DE = "EduBotics speichert noch."
