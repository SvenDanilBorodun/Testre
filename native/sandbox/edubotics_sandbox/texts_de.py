# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What the broker says to a student (spec C, C6-03), as lines of his program's output. How a program ended is the robot
side's sentence (``code_errors_de.py``); these say what it cannot know."""

from __future__ import annotations

PROCESSES_DE = "Das Programm hat zu viele weitere Programme gestartet (höchstens {count} gleichzeitig) und wurde beendet."
FOLDER_DE = "Das Programm hat zu viele oder zu große Dateien geschrieben (höchstens {megabytes} MB) und wurde beendet."
UNWATCHED_DE = "Das Programm konnte auf diesem PC nicht mehr überwacht werden und wurde deshalb beendet."
SAME_NAME_DE = ("„{one}“ und „{other}“ sind unter Windows derselbe Name: Groß- und Kleinschreibung zählt dort nicht. Bitte "
                "eine Datei oder einen Ordner umbenennen.")
RESERVED_NAME_DE = "Den Namen „{name}“ hält Windows für sich selbst frei. Bitte die Datei oder den Ordner umbenennen."
