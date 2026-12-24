# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What the broker says to a student (spec C, C6-03), as lines of his program's output. How a program ended is the robot
side's sentence (``code_errors_de.py``); these say what it cannot know."""

from __future__ import annotations

PROCESSES_DE = ("Das Programm hat zu viele weitere Programme gestartet (höchstens {count} gleichzeitig, es selbst mitgezählt) "
                "und wurde beendet.")
FOLDER_DE = "Das Programm hat zu viele oder zu große Dateien geschrieben (höchstens {megabytes} MB) und wurde beendet."
NOT_CLEAN_DE = ("Vom letzten Programm liegt noch etwas da, das gerade ein anderes Programm dieses PCs offen hält. Deshalb "
                "startet jetzt keines. Bitte in einer Minute noch einmal versuchen.")
STILL_CLEARING_DE = "Die Dateien des letzten Programms werden noch gelöscht. Bitte kurz warten und dann noch einmal starten."
DRIVE_FULL_DE = "Auf dem Laufwerk dieses PCs ist fast kein Platz mehr frei. Bitte Dateien löschen und dann noch einmal starten."
NOT_PREPARED_DE = "Das Programm konnte auf diesem PC nicht bereitgelegt werden. Bitte noch einmal starten."
UNWATCHED_DE = "Das Programm konnte auf diesem PC nicht mehr überwacht werden und wurde deshalb beendet."
SAME_NAME_DE = ("„{one}“ und „{other}“ sind unter Windows derselbe Name: Groß- und Kleinschreibung zählt dort nicht. Bitte "
                "eine Datei oder einen Ordner umbenennen.")
RESERVED_NAME_DE = "Den Namen „{name}“ hält Windows für sich selbst frei. Bitte die Datei oder den Ordner umbenennen."

# About this PC, for its System page and for whoever starts a program all the same (``self_test.outage``).
NOT_SAFE_DE = ("Auf diesem PC können Python- und Java-Programme nicht sicher ausgeführt werden. Blöcke funktionieren weiter. "
               "Bitte die IT informieren.")
BROKEN_DE = ("{broken} starten auf diesem PC nicht. {works} funktionieren weiter. Bitte die IT informieren: Oft hilft "
             "es, EduBotics neu zu installieren.")
SLOW_DE = ("{broken} brauchen auf diesem PC gerade zu lange zum Starten und bleiben deshalb aus. {works} funktionieren "
           "weiter. Bitte die Umgebung noch einmal starten.")
NO_PIPE_DE = ("Python- und Java-Programme konnten nicht bereitgestellt werden. Blöcke funktionieren weiter. Bitte die Umgebung "
              "noch einmal starten.")
