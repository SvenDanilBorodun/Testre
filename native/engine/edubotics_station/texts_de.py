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
                        "gestartet. Bitte USB-Kabel und 12-V-Netzteil des Follower-Arms prüfen und „Umgebung "
                        "starten“ klicken.")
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
NOTHING_RAN_DE = "Unter diesem Windows-Konto lief keine Roboter-Umgebung. Am Arm hat sich nichts geändert."
CANCELLED_DE = "Der Start wurde abgebrochen, weil „Stoppen“ geklickt wurde."
BUSY_DE = "Ein anderer Vorgang läuft gerade. Bitte kurz warten und erneut versuchen."
CLOSING_DE = "EduBotics wird gerade beendet."
START_FAILED_DE = "Die Roboter-Umgebung konnte nicht gestartet werden. Bitte das Protokoll prüfen."
START_SLOW_DE = ("Der Start dauert ungewöhnlich lange und läuft weiter. Bitte das Protokoll ansehen und gleich noch einmal "
                 "prüfen.")
STUCK_DE = ("Ein Teil der Roboter-Umgebung lässt sich nicht beenden. Der Arm kann noch unter Strom stehen: Halte ihn fest "
            "und schalte sein Netzteil aus. Bitte danach den PC neu starten.")
# What is left of a run whose parts did not all end; that one of them is stuck is STUCK_DE's, for as long as it is.
BROKE_DE = ("Die Roboter-Umgebung hat sich unerwartet beendet und startet nicht wieder von selbst. Bitte das Protokoll "
            "prüfen.")
# Why nobody holds the arm (arm_watch.py), shown exactly while it is so. The board lets go of it within minutes, and each is
# read in the first second and in the last: so none names a time.
_MAY_FALL = (" Steht er noch unter Strom, kann er jederzeit weich werden und absinken: Halte ihn fest oder lege ihn ab, "
             "keine Hand darunter.")
ARM_DE = {
    "alone": "Die Roboter-Umgebung hält den Arm nicht mehr." + _MAY_FALL,
    "cut off": "Die Verbindung zum Arm ist unterbrochen." + _MAY_FALL,
    "silent": "Die Roboter-Umgebung antwortet nicht mehr und hält den Arm vielleicht nicht mehr." + _MAY_FALL,
}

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

# The earlier product is on this PC, or was (legacy_product.py, C7-05). For a teacher who has never heard of WSL: what to do,
# and before what. Whatever happened to it, each has to be true, and none may promise that something comes along. Each line is a
# paragraph of the card.
_NOTHING_COMES_ALONG = "Die neue App übernimmt von dort keine Datensätze und keine Kalibrierung."
_ARM_CHECK_AGAIN = " Den Arm-Check machst du in der neuen App einmal neu."
_OMX_STAYS = "\nFür einen OMX-Roboterarm brauchst du weiterhin die frühere Version: Die neue App arbeitet nur mit dem V1."
_FIRST_UPLOAD = (_NOTHING_COMES_ALONG + "\nLade deine Datensätze in der früheren Version im Tab „Daten“ zu Hugging Face hoch, "
                 "bevor sie deinstalliert wird. Das gilt für alle, die an diesem PC aufgenommen haben, und für jedes Windows-Konto."
                 + _ARM_CHECK_AGAIN + _OMX_STAYS)
LEGACY_PRODUCT_DE = {                        # by legacy_product.py's names
    "found": "Auf diesem PC ist noch die frühere EduBotics-Version eingerichtet. " + _FIRST_UPLOAD,
    "maybe": "Falls auf diesem PC noch die frühere EduBotics-Version eingerichtet ist: " + _FIRST_UPLOAD,
    "data only": ("Die frühere EduBotics-Version ist nicht mehr installiert, aber dieses Windows-Konto hat hier noch Daten von ihr. "
                  + _NOTHING_COMES_ALONG + "\nIst ein Datensatz davon noch nicht auf Hugging Face? Dann muss die frühere Version noch "
                  "einmal installiert werden: In ihrem Tab „Daten“ ist er wieder da und lässt sich hochladen." + _ARM_CHECK_AGAIN
                  + _OMX_STAYS),
    "gone": ("Unter diesem Windows-Konto wurde die frühere EduBotics-Version benutzt. Sie ist nicht mehr auf diesem PC. "
             + _NOTHING_COMES_ALONG + " Was zu Hugging Face hochgeladen wurde, liegt dort weiterhin." + _ARM_CHECK_AGAIN + _OMX_STAYS),
}

# The robot of a PC with several accounts.
UNKNOWN_ACCOUNT_DE = "unbekanntes Konto"
KIT_IN_USE_DE = ("Der Roboter wird gerade unter dem Windows-Konto „{name}“ an diesem PC benutzt. Bitte dort zuerst die "
                 "Umgebung stoppen oder EduBotics schließen.")
# For exactly as long as that account has it. The one above is also why a start or a reset came to nothing, read an hour later.
KIT_IN_USE_NOW_DE = KIT_IN_USE_DE + " Der Arm kann unter Strom stehen."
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
CALIBRATION_DE = {
    "none": "",
    "own": "",
    "adopted": "Es gilt die Kalibrierung von {name}{day}.",
    "replaced": ("Es gilt die neuere Kalibrierung von {name}{day}. Die Kalibrierung dieses Kontos ist älter und gilt "
                 "nicht mehr."),
    "older": ("Die zuletzt gültige Kalibrierung ist nicht mehr vorhanden. Es gilt wieder eine ältere: die von {name}{day}. "
              "Wurde am Arm oder am Kameraturm etwas verändert, bitte neu kalibrieren."),
    "missing": ("Die neueste Kalibrierung von {name}{day} konnte nicht übernommen werden. Im Moment gilt keine, und Programme "
                "starten nicht. Bitte Platz auf der Festplatte schaffen, andere Programme schließen und die Umgebung noch einmal "
                "starten."),
    "behind": ("Die neueste Kalibrierung von {name}{day} liegt in einem Ordner, der nicht gelesen werden konnte. Im Moment gilt "
               "keine, und Programme starten nicht. Bitte die Umgebung noch einmal starten. Hilft das nicht, behebt es ein neuer "
               "Arm-Check."),
    "unfit": ("Die neueste Kalibrierung ist die von {name}{day}, und sie ist nicht verwendbar. Im Moment gilt keine, und "
              "Programme starten nicht. Ein neuer Arm-Check behebt das."),
    "kept": ("Der Ordner mit der Kalibrierung dieses Kontos war beim Start nicht lesbar. Es gilt, was vorher galt. Vielleicht gibt "
             "es eine neuere. " + _AGAIN_DE),
    "shut": ("Der Ordner mit der Kalibrierung dieses Kontos war beim Start nicht lesbar. Im Moment gilt keine, und Programme "
             "starten nicht. " + _AGAIN_DE),
    "next": "Beim nächsten Start gilt die Kalibrierung von {name}{day}, wenn sie verwendbar ist.",
    "gone": "Die zuletzt gültige Kalibrierung ist nicht mehr vorhanden, und Programme starten nicht. Bitte neu kalibrieren.",
    "other_arm": ("Für den Arm, der angeschlossen ist, wurde keine Kalibrierung gefunden, nur für einen anderen. Bitte den Arm-Check "
                  "machen. Auch eine neue Steuerplatine zählt als anderer Arm."),
    "arm_changed": ("Für den Arm, der jetzt angeschlossen ist, ist keine Kalibrierung geladen, und Programme starten nicht. Bitte die "
                    "Umgebung stoppen und noch einmal starten. Wurde dieser Arm an diesem PC schon eingemessen, gilt das dann "
                    "wieder."),
    "contract_changed": "Die gespeicherte Kalibrierung passt nicht zu dieser Version von EduBotics. Bitte neu kalibrieren.",
}
CALIBRATION_SKIP_DE = "Arm-Check übersprungen"
CALIBRATION_NEWEST_DE = "Eine neuere für diesen Arm ist auf diesem PC nicht vorhanden."
CALIBRATION_UNSURE_DE = ("Ob das die neueste Kalibrierung dieses Roboters ist, war nicht sicher festzustellen. Im Zweifel bitte neu "
                         "kalibrieren.")
CALIBRATION_OF_NOBODY_DE = "einem hier nicht bekannten Konto (…-{tail})"
CALIBRATION_UNREAD_DE = "Nicht lesbar war zuletzt, was im Ordner von {names} liegt. Vielleicht ist dort eine neuere."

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
LEADER_NOT_READY_DE = "Follower-Arm erkannt. Der Leader-Arm ist angeschlossen, aber nicht bereit: {why}"
LEADER_MISSING_DE = "An diesem Roboter ist kein Leader-Arm angeschlossen."
TELEOP_MISSING_DE = "Diese Version von EduBotics kann den Leader-Arm noch nicht verwenden."
UPDATE_MISSING_DE = "Diese Version von EduBotics kann sich noch nicht selbst aktualisieren."
STOP_FIRST_DE = "Bitte zuerst die Umgebung stoppen."

CAPTURE_DOWN_DE = "Die Kameras sind gerade nicht erreichbar. Bitte kurz warten und erneut versuchen."
NO_PICTURE_DE = "Diese Kamera liefert gerade kein Bild. Bitte die Vorschau noch einmal starten."
NO_CAMERA_NAMED_DE = "Es wurde keine Kamera angegeben."
UNKNOWN_CAMERA_DE = "Diese Kamera wurde beim letzten Suchen nicht gefunden. Bitte „Kameras suchen“ noch einmal klicken."
CAMERA_ROLES_DE = {"scene": "Szene", "gripper": "Greifer"}
CAMERA_ROLES_INVALID_DE = "Die Zuordnung der Kameras ist ungültig."
CAMERA_ROLE_REFUSED_DE = "Diese Rolle gibt es an diesem Roboter nicht. Möglich ist {roles}."
CAMERA_ROLES_TWICE_DE = "Jede Kamera und jede Rolle kann nur einmal zugeordnet werden."
CAMERAS_SET_DE = "{count} Kamera(s) zugeordnet."
CAMERAS_CHANGED_DE = ("Die Kameras wurden inzwischen umgesteckt. Bitte „Kameras suchen“ noch einmal klicken, die Bilder ansehen und "
                      "dann zuordnen.")
CAMERAS_ALIKE_DE = ("Achtung: Es gibt zwei Kameras vom gleichen Modell, und EduBotics kann sie nicht unterscheiden. Nach jedem "
                    "Umstecken müssen die Rollen neu zugeordnet werden, auch wenn der PC dabei aus war oder geschlafen hat.")
TIER_TAKES_NO_PICTURES_DE = ("Der Roboter bekommt gerade keine Kamerabilder. Bitte die Umgebung stoppen und noch einmal starten.")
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
RESET_DONE_DE = "Die EduBotics-Daten dieses Windows-Kontos und die Einstellungen des Roboters wurden gelöscht."
RESET_REMAINS_DE = "Für diesen Roboter gilt jetzt die Kalibrierung eines anderen Kontos. Sie kann älter sein."
