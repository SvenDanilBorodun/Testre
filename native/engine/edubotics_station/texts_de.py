# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What the station says to a student (spec C, C4-08a; Appendix 4 B1.4, B4, B6), in German. The sentences of the arm are
spec B's (``edubotics_boardproto.texts_de``) and reach the page through the arm link's verdict; those of the port and
the settings stay with ``ports`` and ``settings``."""

from __future__ import annotations

# The robot's environment.
TIER_NOT_READY_DE = ("Die Roboter-Umgebung ist nach zwei Minuten noch nicht bereit und wurde beendet. Bitte „Umgebung "
                     "starten“ noch einmal klicken. Hilft das nicht, bitte den PC neu starten.")
TIER_KEEPS_ENDING_DE = ("Die Roboter-Umgebung hat sich dreimal hintereinander beendet und wird nicht mehr von selbst neu "
                        "gestartet. Bitte USB-Kabel und 12-V-Netzteil des Arms prüfen und „Umgebung starten“ klicken.")
CHILD_BLOCKED_DE = ("Windows hat ein Programm von EduBotics nicht gestartet. Vielleicht blockiert es eine Schutzsoftware. "
                    "Bitte die IT ansprechen.")
NOT_BACK_DE = "Die Roboter-Umgebung hat sich beendet und startet nicht wieder. {why}"
CAPTURE_KEEPS_ENDING_DE = ("Die Kameras lassen sich gerade nicht verwenden: Das Kamera-Programm beendet sich immer wieder. "
                           "Bitte die Kameras einmal aus- und wieder einstecken.")
PHASES_DE = {                                # (from, to): the Protokoll line, supervisor.py's names of its phases
    ("preparing", "starting"): "[INFO] Die Roboter-Umgebung wird gestartet …",
    ("starting", "up"): "[INFO] Die Roboter-Umgebung ist gestartet.",
    ("up", "stopping"): "[INFO] Die Roboter-Umgebung wird beendet …",
    ("ending", "down"): "[INFO] Die Roboter-Umgebung ist beendet.",
    ("stopping", "down"): "[INFO] Die Roboter-Umgebung ist beendet.",
    ("ending", "waiting"): "[WARNUNG] Die Roboter-Umgebung hat sich unerwartet beendet und startet gleich neu.",
    ("stopping", "waiting"): "[WARNUNG] Die Roboter-Umgebung hat sich unerwartet beendet und startet gleich neu.",
}
STARTED_DE = "Roboter-Umgebung gestartet."
ALREADY_UP_DE = "Die Roboter-Umgebung läuft bereits."
STOPPED_DE = "Roboter-Umgebung gestoppt."
CANCELLED_DE = "Der Start wurde abgebrochen, weil „Stoppen“ geklickt wurde."
BUSY_DE = "Ein anderer Vorgang läuft gerade. Bitte kurz warten und erneut versuchen."
CLOSING_DE = "EduBotics wird gerade beendet."
START_FAILED_DE = "Die Roboter-Umgebung konnte nicht gestartet werden. Bitte das Protokoll prüfen."
START_SLOW_DE = ("Der Start dauert ungewöhnlich lange und läuft weiter. Bitte das Protokoll ansehen und gleich noch einmal "
                 "prüfen.")
STUCK_DE = ("Ein Teil der Roboter-Umgebung lässt sich nicht beenden. Der Arm kann noch unter Strom stehen: Halte ihn fest "
            "und schalte sein Netzteil aus. Bitte danach den PC neu starten.")

# The arms.
ARM_LINK_MISSING_DE = "Diese Version von EduBotics kann noch keinen Roboterarm verbinden."
LOOK_FAILED_DE = "Die Arme konnten nicht geprüft werden. Bitte kurz warten und „Arme verbinden“ noch einmal klicken."
SCAN_WHILE_RUNNING_DE = ("Die Umgebung läuft. Bitte zuerst „Stoppen“ klicken, dann die Arme neu verbinden.")

# Where an account's data lies (the policy ``DataRoot``). Each names the template, for the IT.
_DATA_ROOT = "EduBotics kann nicht starten: Die Richtlinie „DataRoot“ ({path}) "
_ASK_THE_IT = " Bitte die IT ansprechen."
DATA_ROOT_NO_PATH_DE = _DATA_ROOT + "ist kein vollständiger Pfad auf diesem PC." + _ASK_THE_IT
DATA_ROOT_SHARED_DE = (_DATA_ROOT + "nennt kein Konto. Sie muss %USERNAME% oder %USERSID% enthalten, sonst würden sich alle "
                       "Konten dieses PCs einen Ordner teilen." + _ASK_THE_IT)
DATA_ROOT_DISK_DE = (_DATA_ROOT + "liegt nicht auf einer festen Festplatte dieses PCs mit dem Dateisystem NTFS." + _ASK_THE_IT)
DATA_ROOT_SYNCED_DE = (_DATA_ROOT + "liegt in einem Ordner, der mit einer Cloud abgeglichen wird. Aufnahmen gingen dort "
                       "verloren." + _ASK_THE_IT)
DATA_ROOT_OTHER_PRODUCT_DE = _DATA_ROOT + "liegt im Ordner der früheren EduBotics-Version." + _ASK_THE_IT
DATA_ROOT_NOT_PRIVATE_DE = ("EduBotics kann nicht starten: Den Ordner {path} dürfen auch andere Konten dieses PCs lesen "
                            "oder ändern, oder er gehört einem anderen Konto." + _ASK_THE_IT)

# The robot of a PC with several accounts.
UNKNOWN_ACCOUNT_DE = "unbekanntes Konto"
KIT_IN_USE_DE = ("Der Roboter wird gerade unter dem Windows-Konto „{name}“ an diesem PC benutzt. Bitte dort zuerst die "
                 "Umgebung stoppen oder EduBotics schließen.")
_FILE_BLOCKED = ("Die Datei „{path}“ lässt sich nicht öffnen, obwohl gerade niemand den Roboter benutzt. Bitte die IT "
                 "bitten, EduBotics neu zu installieren. ")
KIT_LOCK_BLOCKED_DE = _FILE_BLOCKED + "Bis dahin kann an diesem PC niemand den Roboter starten."
KIT_FILE_BLOCKED_DE = _FILE_BLOCKED + "Bis dahin sind die Einstellungen der Kameras nicht verfügbar."
KIT_DAMAGED_DE = ("Die Einstellungen der Kameras dieses Roboters waren beschädigt und wurden zurückgesetzt. Bitte die Kameras "
                  "neu zuordnen.")
KIT_ROOT_BLOCKED_DE = ("Der gemeinsame Ordner von EduBotics auf diesem PC fehlt oder gehört nicht der Verwaltung des PCs. Der "
                       "Roboter kann so nicht benutzt werden. Bitte die IT bitten, EduBotics neu zu installieren.")
KIT_CALIB_FOLDER_BLOCKED_DE = ("Der Kalibrier-Ordner dieses Kontos ist auf diesem PC blockiert: „{path}“. Bitte die IT "
                               "ansprechen. Was im Weg ist, steht in der Protokoll-Datei „station.log“.")
KIT_UNTRUSTED_FOLDERS_DE = "Diese Kalibrier-Ordner auf diesem PC werden nicht verwendet: {folders}. Bitte die IT ansprechen."
VERDICTS_DE = {
    "name": "der Name gehört zu keinem Konto", "reparse": "kein echter Ordner", "owner_unreadable": "nicht lesbar",
    "owner_mismatch": "gehört einem anderen Konto", "dacl": "andere Konten dürfen darin schreiben",
}

# Whose calibration holds and why, by the word ``edubotics_robot.kit_state`` (and ``calibration.look``) has for it. Each has to
# be true for as long as the page shows it, so what was so at a start is told as past.
_AGAIN_DE = "Bitte die Umgebung beenden und noch einmal starten."
_CHANGED_DE = "Wurde am Arm oder am Kameraturm etwas verändert, bitte neu kalibrieren."
CALIBRATION_DE = {
    "none": "",
    "own": "",
    "adopted": "Es gilt die Kalibrierung von {name}{day}.",
    "replaced": ("Es gilt die neuere Kalibrierung von {name}{day}. Die Kalibrierung dieses Kontos ist älter und wurde "
                 "beiseitegelegt."),
    "older": ("Die zuletzt gültige Kalibrierung ist nicht mehr vorhanden. Es gilt wieder eine ältere: die von {name}{day}. "
              + _CHANGED_DE),
    "newer_unfit": ("Die neuere Kalibrierung von {newer} ist nicht verwendbar. Es gilt eine ältere: die von {name}{day}. "
                    + _CHANGED_DE),
    "stuck": ("Die neuere Kalibrierung von {newer} konnte nicht übernommen werden. Es gilt noch die ältere von {name}{day}. "
              + _AGAIN_DE),
    "missing": "Die Kalibrierung von {newer} konnte nicht übernommen werden. Im Moment gilt keine. " + _AGAIN_DE,
    "not_removed": "Die Kalibrierung, die jetzt gilt, ist überholt und konnte nicht entfernt werden. " + _AGAIN_DE,
    "kept": ("Der Ordner mit der Kalibrierung dieses Kontos war beim Start nicht lesbar. Es gilt, was vorher galt. Vielleicht gibt "
             "es eine neuere. " + _AGAIN_DE),
    "next": "Beim nächsten Start gilt die Kalibrierung von {name}{day}, wenn sie verwendbar ist.",
    "gone": "Die zuletzt gültige Kalibrierung ist nicht mehr vorhanden. Bitte neu kalibrieren.",
    "rejected": "Die Kalibrierung dieses Kontos ist nicht verwendbar und wurde beiseitegelegt. Bitte neu kalibrieren.",
    "unfit": "Die Kalibrierung von {newer} ist nicht verwendbar. Bitte neu kalibrieren.",
    "contract_changed": "Die gespeicherte Kalibrierung passt nicht zu dieser Version von EduBotics. Bitte neu kalibrieren.",
}
CALIBRATION_NEWEST_DE = "Eine neuere ist auf diesem PC nicht vorhanden."
CALIBRATION_OF_NOBODY_DE = "einem hier nicht bekannten Konto (…-{tail})"
CALIBRATION_UNREAD_DE = "Nicht lesbar war zuletzt der Ordner von {names}. Vielleicht liegt dort eine neuere."

# „Netzwerk prüfen“.
NET_CLOUD_DE = "Cloud-Dienst erreichbar"
NET_SUPABASE_DE = "Anmeldung und Datenbank erreichbar"
NET_HUB_DE = "Hugging Face erreichbar (Datensätze und Modelle)"
NET_INFERENCE_DE = "Cloud-Inferenz erreichbar"
NET_BLOCKED_DE = "Nicht erreichbar. Bitte die Internetverbindung prüfen. IT: ausgehend TCP 443 zu {hosts} freigeben."
NET_TLS_DE = "Verschlüsselte Verbindungen werden anerkannt"
NET_TLS_INSPECTED_DE = "Die Schule prüft verschlüsselte Verbindungen; EduBotics funktioniert damit"
NET_TLS_REFUSED_DE = ("Ein Zertifikat wird von diesem PC nicht anerkannt. IT: das Zertifikat des Filters in den "
                      "Zertifikatspeicher von Windows aufnehmen oder die Adressen von der Prüfung ausnehmen.")
NET_CLOCK_DE = "Die Uhr dieses PCs geht richtig"
NET_CLOCK_OFF_DE = ("Die Uhr dieses PCs geht um etwa {minutes} Minuten falsch; Anmeldung und Zertifikate schlagen dann fehl. "
                    "Bitte in den Windows-Einstellungen „Uhrzeit automatisch festlegen“ einschalten.")

ROOT_TOO_LONG_DE = ("Der Name des Ordners für die Daten dieses Windows-Kontos ist zu lang: „{path}“. Windows könnte darin keine "
                    "Aufnahme speichern. Bitte die IT bitten, in Windows lange Pfade einzuschalten („LongPathsEnabled“) oder mit "
                    "der Richtlinie „DataRoot“ einen Ordner mit höchstens {most} Zeichen festzulegen.")

# The System page's other answers.
NOT_FOUND_DE = "Nicht gefunden."
NO_SUCH_JOB_DE = "Auftrag nicht gefunden."
MAINTENANCE_AT_PC_DE = "Das geht nur direkt am PC, an dem der Roboter angeschlossen ist."
FILE_FAILED_DE = ("Eine Datei von EduBotics lässt sich gerade nicht lesen oder schreiben. Bitte gleich noch einmal versuchen und "
                  "prüfen, ob auf diesem PC noch Speicherplatz frei ist.")
UNFORESEEN_DE = ("Das hat nicht geklappt, und EduBotics weiß nicht, warum. Bitte noch einmal versuchen. Hilft das nicht, "
                 "bitte die IT ansprechen: Mehr dazu steht in der Protokoll-Datei „station.log“.")
CLOUD_ONLY_DE = "Cloud-Modus aktiv. Die Oberfläche läuft bereits."
ARMS_NOT_ASKED_DE = "Bitte zuerst den Follower-Arm verbinden: „Arme verbinden“ klicken."
ARMS_FOUND_DE = "Beide Arme erkannt."
FOLLOWER_FOUND_DE = "Follower-Arm erkannt, kein Leader-Arm."
LEADER_MISSING_DE = "An diesem Roboter ist kein Leader-Arm angeschlossen."
TELEOP_MISSING_DE = "Diese Version von EduBotics kann den Leader-Arm noch nicht verwenden."
UPDATE_MISSING_DE = "Diese Version von EduBotics kann sich noch nicht selbst aktualisieren."
STOP_FIRST_DE = "Bitte zuerst die Umgebung stoppen."

CAPTURE_MISSING_DE = "Diese Version von EduBotics kann noch keine Kameras öffnen."
CAPTURE_DOWN_DE = "Die Kameras sind gerade nicht erreichbar. Bitte kurz warten und erneut versuchen."
CAPTURE_CODES_DE = {
    "media_feature_pack": ("Auf diesem PC können keine Kameras geöffnet werden: Windows fehlt das „Media Feature Pack“. Bitte "
                           "die IT bitten, es zu installieren."),
}
NO_CAMERA_NAMED_DE = "Es wurde keine Kamera angegeben."
UNKNOWN_CAMERA_DE = "Diese Kamera wurde beim letzten Suchen nicht gefunden. Bitte „Kameras suchen“ noch einmal klicken."
CAMERA_ROLES_DE = {"scene": "Szene", "gripper": "Greifer"}
CAMERA_ROLES_INVALID_DE = "Die Zuordnung der Kameras ist ungültig."
CAMERA_ROLE_REFUSED_DE = "Diese Rolle gibt es an diesem Roboter nicht. Möglich ist {roles}."
CAMERA_ROLES_TWICE_DE = "Jede Kamera und jede Rolle kann nur einmal zugeordnet werden."
CAMERAS_SET_DE = "{count} Kamera(s) zugeordnet."
CAMERA_PROFILE_INVALID_DE = "Dieses Kameraprofil gibt es nicht."
SCENE_CAMERA_FIRST_DE = "Bitte zuerst eine Kamera als Szenen-Kamera zuordnen."
TOWER_ON_DE = "Turm-Kamera ausgewählt. Gilt ab dem nächsten „Umgebung starten“."
TOWER_OFF_DE = "Turm-Kamera abgewählt. Gilt ab dem nächsten „Umgebung starten“."
WRIST_CAMERA_INVALID_DE = "Bitte angeben, ob es eine Handgelenk-Kamera gibt."
WRIST_CAMERA_ON_DE = "Handgelenk-Kamera eingeschaltet. Gilt ab dem nächsten „Umgebung starten“."
WRIST_CAMERA_OFF_DE = "Handgelenk-Kamera ausgeschaltet. Gilt ab dem nächsten „Umgebung starten“."

ROBOT_TYPE_DE = "Diese App kennt nur einen Roboter: „{name}“."
ROBOT_TYPE_SET_DE = "Robotertyp: {name}."
RESET_TWICE_DE = "Bitte beide Häkchen setzen, um das Zurücksetzen zu bestätigen."
RESET_WORD_DE = "Zur Bestätigung bitte das Wort „{word}“ eintippen."
RESET_LEFT_DE = ("Nicht alles konnte gelöscht werden, weil ein anderes Programm Dateien geöffnet hat. Bitte andere Programme "
                 "schließen und noch einmal zurücksetzen.")
RESET_DONE_DE = "Die Daten dieses Windows-Kontos und die Einstellungen des Roboters wurden gelöscht."
RESET_REMAINS_DE = "Für diesen Roboter gilt jetzt die Kalibrierung eines anderen Kontos. Sie kann älter sein."
