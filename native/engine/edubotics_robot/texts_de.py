# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What the robot tier says to a student in its own words (spec C, C4-09), in German. The sentences of the arm are spec B's
(``edubotics_boardproto.texts_de``), those of the activation and of a refused glide today's agent's and driver's; all of them
reach the page unchanged."""

CLOUD_ARM_LINK_LOST_DE = ("Die Cloud-Inferenz wurde beendet, weil die Verbindung zum Roboterarm länger als eine Sekunde "
                          "unterbrochen war. Der Arm hält seine Stellung. Bitte starte die Inferenz neu.")
CLOUD_BAD_ACTION_DE = ("Die Cloud-Inferenz wurde beendet, weil eine Aktion nicht zu diesem Roboter passt. Bitte starte die "
                       "Inferenz neu.")
ARM_BOARD_RESTARTED_DE = ("Die Steuerplatine des Roboterarms wurde neu gestartet. Bitte aktiviere den Roboter erneut.")
ARM_IS_STIFF_DE = ("Der Arm ist bestromt und steht still. Er fährt erst in die Grundstellung, wenn du auf der Startseite auf "
                   "„Roboter aktivieren“ drückst.")
ARM_IS_LIMP_DE = ("Der Arm ist weich und bleibt es, bis du auf der Startseite auf „Roboter aktivieren“ drückst. Dann wird er "
                  "fest und fährt in die Grundstellung.")
CAME_BACK_DE = "Die Roboter-Umgebung ist nach einem Fehler von selbst neu gestartet."
STATION_SILENT_DE = "EduBotics antwortet gerade nicht. Der Arm bleibt, wie er ist. Bitte versuche es gleich noch einmal."
OVERTAKEN_DE = ("Der Arm wurde inzwischen angehalten, losgelassen oder von etwas anderem bewegt. Bitte versuche es noch "
                "einmal, wenn er ruhig steht.")
RUN_IS_ON_DE = "Gerade läuft eine Cloud-Inferenz. Bitte stoppe sie zuerst und aktiviere dann den Roboter."
ACTIVATION_FAILED_DE = ("[FEHLER] Die Aktivierung ist fehlgeschlagen. Bitte noch einmal auf „Roboter aktivieren“ drücken. "
                        "Hilft das nicht, bitte die Umgebung neu starten.")
