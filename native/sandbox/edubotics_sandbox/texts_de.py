# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What the sandbox says (spec C, C6-03). How a program ended is the robot side's sentence (``code_errors_de.py``); these say what it
cannot know."""

from __future__ import annotations

# A line of his program's output, to a pupil of thirteen: what is so, and what he does now.
NOT_HERE_DE = ("An deinem Programm liegt es nicht: Auf diesem PC startet gerade kein {language}-Programm. Versuch es noch einmal. Klappt es "
               "wieder nicht, sag deiner Lehrkraft Bescheid, dann muss sich die IT den PC ansehen. Mit Blöcken kannst du weiterarbeiten.")
NOT_CLEAN_DE = ("Eine Datei von deinem letzten Programm ist auf diesem PC noch in Benutzung, deshalb startet das neue nicht. Warte eine "
                "Minute und drücke dann noch einmal auf „Start“.")
DRIVE_FULL_DE = ("Auf diesem PC ist fast kein Speicherplatz mehr frei, deshalb kann gerade kein Programm laufen. Lösche Dateien, die du "
                 "nicht mehr brauchst, oder sag deiner Lehrkraft Bescheid.")
WRITTEN_DE = ("Dein Programm hat mehr als {megabytes} MB in Dateien geschrieben und wurde deshalb beendet. Schau nach, ob es in einer "
              "Schleife immer weiter schreibt.")
SAME_NAME_DE = ("Die Datei „{name}“ gibt es in deinem Projekt schon einmal, nur mit anderen Groß- und Kleinbuchstaben. Für Windows ist "
                "das derselbe Name. Benenne eine der beiden Dateien um.")

# About this PC, to whoever looks after it: the System page and the installer's check (``self_test``).
NOT_SAFE_DE = ("Auf diesem PC können Python- und Java-Programme nicht sicher ausgeführt werden. Blöcke funktionieren weiter. "
               "Bitte die IT informieren.")
BROKEN_DE = ("{broken} starten auf diesem PC nicht. {works} funktionieren weiter. Bitte die IT informieren: Oft hilft "
             "es, EduBotics neu zu installieren.")
