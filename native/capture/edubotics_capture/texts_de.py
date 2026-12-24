# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What the capture process says to a student (spec C, C4-10, C4-10b), in German. The station passes it on and holds no copy
(Appendix 2 T3), as it does with the sentences of today's bridge (``camera_bridge.SCENE_PROBE_*``)."""

from __future__ import annotations

ROLES_DE = {"tower": "Turm-Kamera", "scene": "Szenen-Kamera", "gripper": "Handgelenk-Kamera"}

CAPTURE_ABSENT_DE = "Die {role} ist nicht angeschlossen. Bitte das USB-Kabel prüfen."
CAPTURE_LOST_DE = "Die {role} ist ausgefallen — sie wird neu verbunden, sobald sie wieder da ist."
CAPTURE_IN_USE_DE = ("Die {role} wird gerade von einem anderen Programm benutzt (zum Beispiel Teams oder die Kamera-App). "
                     "Bitte dieses Programm schließen.")
CAPTURE_PRIVACY_DE = ("Windows blockiert den Kamera-Zugriff für Desktop-Apps. Bitte in den Windows-Einstellungen unter „Datenschutz "
                      "und Sicherheit“, „Kamera“ den Schalter „Desktop-Apps den Zugriff auf Ihre Kamera erlauben“ einschalten.")
CAPTURE_SILENT_DE = ("Die {role} liefert keine Bilder und wird neu geöffnet. Bitte andere Programme schließen, die die Kamera "
                     "benutzen, und das USB-Kabel prüfen.")
CAPTURE_DAMAGED_DE = "Die {role} liefert beschädigte Bilder und wird neu geöffnet. Bitte das USB-Kabel und die Verlängerung prüfen."
CAPTURE_UNSTEADY_DE = "Die {role} verliert immer wieder die Verbindung. Bitte das USB-Kabel fest einstecken oder austauschen."
CAPTURE_HUNG_DE = ("Die {role} antwortet nicht mehr. Bitte ihr USB-Kabel einmal aus- und wieder einstecken. Hilft das nicht, bitte "
                   "die Umgebung stoppen und neu starten.")
CAPTURE_UNCOMPRESSED_DE = "Die {role} liefert kein komprimiertes Bild (MJPG) — die Bildrate kann sinken."
CAPTURE_TOO_DARK_DE = "Die {role} sieht zu wenig Licht. Bitte den Raum heller machen."
CAPTURE_REBOUND_DE = "Die {role} steckt jetzt an einem anderen Anschluss und wurde wieder zugeordnet."
CAPTURE_REASSIGN_DE = ("Die {role} wurde an einem anderen Anschluss eingesteckt. Bitte auf der System-Seite die Kamera-Rollen neu "
                       "zuordnen.")
CAPTURE_BACK_DE = "Die {role} liefert wieder Bilder."

# No camera at all.
CAPTURE_NO_MEDIA_DE = ("Auf diesem PC können keine Kameras geöffnet werden: Windows fehlt das „Media Feature Pack“. Bitte die IT "
                       "bitten, es zu installieren.")
CAPTURE_BROKEN_DE = ("Auf diesem PC können keine Kameras geöffnet werden: Ein Teil von EduBotics fehlt oder ist beschädigt. Bitte "
                     "EduBotics neu installieren.")

# A preview that ended. The page shows that there is no picture; the Protokoll says why.
PREVIEW_ENDED_DE = "Die Kamera-Vorschau wurde beendet: {why}"
PREVIEW_CAMERA_DE = "Kamera"
PREVIEW_SILENT_DE = "Die Kamera liefert keine Bilder mehr. Bitte das USB-Kabel prüfen und die Vorschau noch einmal starten."
PROBE_STOPPED_DE = "Die Prüfung der Turm-Kamera wurde abgebrochen, weil die Kameras gerade für die Roboter-Umgebung gebraucht werden."
PROBE_STARTED_DE = "Die Turm-Kamera wird geprüft. Das kann bis zu einer Minute dauern."
