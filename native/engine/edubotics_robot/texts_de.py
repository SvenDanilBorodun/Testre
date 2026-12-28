# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What the robot tier says to a student in its own words (spec C, C4-09), in German. The sentences of the arm are spec B's
(``edubotics_boardproto.texts_de``), those of the activation and of a refused glide today's agent's and driver's; all of them
reach the page unchanged."""

CLOUD_ARM_LINK_LOST_DE = ("Die Cloud-Inferenz wurde beendet, weil die Verbindung zum Roboterarm länger als eine Sekunde "
                          "unterbrochen war. Der Arm hält seine Stellung. Bitte drücke auf der Startseite „Roboter aktivieren“ und "
                          "starte dann die Inferenz neu.")
CLOUD_BAD_ACTION_DE = ("Die Cloud-Inferenz wurde beendet, weil eine Aktion nicht zu diesem Roboter passt. Bitte starte die "
                       "Inferenz neu.")
ARM_BOARD_RESTARTED_DE = ("Die Steuerplatine des Roboterarms wurde neu gestartet. Bitte aktiviere den Roboter erneut.")
ARM_IS_STIFF_DE = ("Der Arm ist bestromt und steht still. Er fährt erst in die Grundstellung, wenn du auf der Startseite auf "
                   "„Roboter aktivieren“ drückst.")
ARM_IS_LIMP_DE = ("Der Arm ist weich und bleibt es, bis du auf der Startseite auf „Roboter aktivieren“ drückst. Dann wird er "
                  "fest und fährt in die Grundstellung.")
NOT_ACTIVATED_DE = "Der Roboter ist nicht aktiviert. Bitte drücke zuerst auf der Startseite „Roboter aktivieren“."
CAME_BACK_DE = "Die Roboter-Umgebung ist nach einem Fehler von selbst neu gestartet."
STATION_SILENT_DE = "EduBotics antwortet gerade nicht. Der Arm bleibt, wie er ist. Bitte versuche es gleich noch einmal."
OVERTAKEN_DE = ("Der Arm wurde inzwischen angehalten, losgelassen oder von etwas anderem bewegt. Bitte versuche es noch "
                "einmal, wenn er ruhig steht.")
RUN_IS_ON_DE = "Gerade läuft eine Cloud-Inferenz. Bitte stoppe sie zuerst und aktiviere dann den Roboter."
ACTIVATION_FAILED_DE = ("[FEHLER] Die Aktivierung ist fehlgeschlagen. Bitte noch einmal auf „Roboter aktivieren“ drücken. "
                        "Hilft das nicht, bitte die Umgebung neu starten.")
_THEN_ACTIVATE = "Zum Weitermachen bitte auf der Startseite „Roboter aktivieren“ drücken."
SERVOS_ANSWER_AGAIN_DE = f"Die Servos des Arms antworten wieder. {_THEN_ACTIVATE}"
ARM_LET_GO_DE = f"Die Bewegung ist beendet, weil der Arm losgelassen oder neu festgesetzt wurde. {_THEN_ACTIVATE}"
PIECE_LOST_DE = "Die Bewegung ist beendet, weil ein Teil von ihr nicht beim Roboterarm angekommen ist."
STOP_LOST_DE = "Der Roboterarm hat „Stopp“ noch nicht bestätigt. Er hält an, sobald er wieder antwortet."
ENVIRONMENT_ENDS_DE = "Die Roboter-Umgebung wird gerade beendet."
NO_POWER_DE = f"Die Bewegung ist beendet, weil der Arm keinen Strom hat. {_THEN_ACTIVATE}"
ENDED_BY_THE_PRESS_DE = ("Die Bewegung ist beendet, weil „Roboter aktivieren“ gedrückt wurde. Du kannst neu starten, sobald der "
                         "Roboter wieder aktiv ist.")
NOT_WHILE_ACTIVATING_DE = "Der Roboter wird gerade aktiviert. Bitte starte noch einmal, sobald er aktiv ist."
MOTION_STAYS_DE = ("Das letzte Programm lässt sich gerade nicht beenden, deshalb fährt der Arm nicht los. Bitte drücke gleich noch "
                   "einmal auf „Roboter aktivieren“. Hilft das nicht, bitte die Umgebung neu starten.")


def over(sentence_de: str) -> str:
    """Why nothing moves the arm any more, and what the student does then: the arm's own sentence, and the way on where it does
    not name it."""
    return sentence_de if "aktivier" in sentence_de else f"{sentence_de} {_THEN_ACTIVATE}".lstrip()


def plain(sentence_de: str) -> str:
    """Without the mark the Protokoll and the activation's card go by: a program's own error has none."""
    return sentence_de.partition("] ")[2] if sentence_de.startswith("[") else sentence_de
