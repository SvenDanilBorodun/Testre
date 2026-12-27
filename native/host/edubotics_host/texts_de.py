# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What the window itself says to a student (spec C, C4-12), in German: its own panels, and the boxes for when there is no window.
What the page says of the same moment is said here word for word (``test_host_session.py``)."""

from __future__ import annotations

# The app's name wherever a person sees one: its window, its icons, „Installierte Apps“, the installer. The one place: build.ps1 hands it on
# to the launcher and the installer. The WSL product beside it on the same PC is „EduBotics“.
APP_DE = "EduBotics V1"
_ASK_THE_IT = "Bitte EduBotics neu installieren oder die IT ansprechen."
_NOT_STARTED = "EduBotics konnte nicht gestartet werden"

# What is so of the robot, below every panel (``machine.Machine.robot``). No panel says anything of it itself: what one says can be
# read an hour later, when it is not so any more. Nor does it say whose robot it is, which nobody tells the window: the page may be
# shown beside another account's. One that may move of itself is not to be held.
_MAY_MOVE = ("Der Roboter kann sich noch bewegen: Fass ihn nicht an. Steht der Arm unter Strom, kann er jederzeit weich werden: keine Hand "
             "darunter.")
ROBOT_DE = {
    "nothing": "",
    "runs": _MAY_MOVE + " Hast du ihn hier gestartet, hältst du ihn an, indem du dieses Fenster schließt.",
    "ends": _MAY_MOVE,
    "alone": "Steht der Roboterarm unter Strom, kann er jederzeit weich werden: Halte ihn fest oder lege ihn ab, keine Hand darunter.",
}
# Nobody tells the window what a station that is made to end can still do: it promises nothing. 175 s at the longest.
_SAVES = "eine laufende Aufnahme wird vorher noch gespeichert, wenn das noch geht."
_MINUTES = " Das kann bis zu drei Minuten dauern."

# ``machine.Screen.name``: the line above, and what is said below it. ``{}`` is the screen's detail.
PANELS_DE = {
    "starting": ("EduBotics wird gestartet …", ""),
    "still looking": ("EduBotics wird gestartet …", "Der Start dauert ungewöhnlich lange: Der Ordner von EduBotics antwortet noch nicht. Bitte "
                      "warten. Hilft das nicht, bitte den PC neu starten."),
    "late": ("EduBotics wird gestartet …", "Der Start dauert ungewöhnlich lange. Er läuft weiter: Du kannst warten oder es noch "
             "einmal versuchen."),
    "last one": ("EduBotics wird gleich gestartet …", "Die letzte Sitzung wird noch beendet, " + _SAVES + _MINUTES + " Bitte warten."),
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
    "station silent": ("EduBotics antwortet nicht", "„Erneut versuchen“ beendet EduBotics und startet es neu. E" + _SAVES[1:]),
    "ending": ("EduBotics wird neu gestartet …", "Die letzte Sitzung wird noch beendet, " + _SAVES + _MINUTES),
    "close question": ("EduBotics beenden?", "Eine hier gestartete Roboter-Umgebung wird beim Schließen beendet, " + _SAVES + " Den Roboterarm "
                       "hält danach niemand mehr. Fass ihn erst an, wenn EduBotics beendet ist: Halte ihn dann fest oder lege ihn ab, keine Hand "
                       "darunter."),
    "arm question": ("EduBotics beenden?", ""),
    "closing": ("EduBotics wird beendet", "E" + _SAVES[1:] + _MINUTES + " Danach schließt sich dieses Fenster von selbst."),
    "closing soon": ("EduBotics wird beendet", ""),
    "webview2 missing": (_NOT_STARTED, "EduBotics braucht die „Microsoft Edge WebView2 Runtime“. Sie fehlt auf diesem PC oder ist "
                         "gesperrt. Bitte im Browser nach „WebView2 Runtime herunterladen“ suchen, auf der Seite von Microsoft den „Evergreen "
                         "Bootstrapper“ herunterladen und öffnen und danach hier auf „Erneut versuchen“ klicken. Wer auf diesem PC nichts "
                         "installieren darf, bittet die IT darum."),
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

# Windows shows it while a logoff waits for the app, beside its own „Trotzdem abmelden“.
LOGOFF_DE = "EduBotics wird beendet und speichert vielleicht noch eine Aufnahme."

# ``selftest.py``: a teacher reads it and sends it on, and the installer shows the last line. The launcher and the installer say some of it as
# well, in words of their own language's file: ``test_packaging_shape.py`` holds them equal.
PARTS_DE = {
    "engine": "Roboter, Aufnahme und Modelle", "capture": "Kameras", "station": "Start und Ende", "window": "Fenster",
    "programs": "Python- und Java-Programme",
}
IN_ORDER_DE = "in Ordnung"
WORKS_DE = "EduBotics {} funktioniert auf diesem PC."
NOT_STARTED_DE = "EduBotics startet auf diesem PC nicht. " + _ASK_THE_IT
APP_RUNS_DE = "nicht geprüft, weil EduBotics unter diesem Windows-Konto gerade läuft"
NO_DESKTOP_DE = "nicht geprüft, weil diese Prüfung ohne Bildschirm läuft"
PROGRAMS_SILENT_DE = "Python- und Java-Programme antworten auf diesem PC nicht. Blöcke funktionieren weiter. Bitte die IT informieren."
INSTALL_DAMAGED_DE = "Ein Teil von EduBotics fehlt oder ist beschädigt: {}. " + _ASK_THE_IT
POLICY_BLOCK_DE = ("Windows hat EduBotics blockiert (Smart App Control oder eine Richtlinie der Schule). Bitte die IT bitten, EduBotics über das "
                   "Installationspaket für alle Benutzer einzurichten.")
SAC_BLOCKS_PILOT_DE = ("Auf diesem PC ist „Smart App Control“ nicht ausgeschaltet. Diese Testversion ist noch nicht signiert und läuft nur, wenn "
                       "Smart App Control aus ist. Bitte die IT ansprechen.")
