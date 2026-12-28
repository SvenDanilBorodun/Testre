# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The German sentence of every board and arm-link code (spec B, B13; appendix protocol §4.1, §4.3).

``sentence(code, **params)`` answers the sentence a student reads for a code (its number or its name).
Every code whose ``displayed`` flag is set (``codes.py``, rendered from ``bp_schema.py``) has one; the
not-displayed codes (``empty_trajectory``, ``traj_done``, ``stop_done``, ``probe_result``, ``boot``,
``leader_ok``, ``ipc_overflow`` and the probe sub-code ``ok``) have none and are refused here (FX-G5).
Two keys are not codes: ``remedy_edge`` and ``remedy_wrongway``, the driver's boot remedies.
``PENDING_CODES`` are arm-link codes the protocol schema does not number yet (none today; the rail's
``traj_aborted`` and the board client's ``arm_spec_missing`` were ones until bp_schema numbered them 126
and 74): their sentence is answered by name until the schema numbers them, from then on like every displayed
code.

**Ported** sentences are today's V1 driver's, byte for byte for the same inputs
(``test_native_texts_de.py`` renders both): the torque-on guards (``edge``, ``edge_at_boot``,
``wrongway``, ``read``, ``read_after_energise``), the boot probe (``all_silent``, ``missing``, ``model``,
``band``), the rail's refusals, the bus-fault latch and its end, the status bits, the failed torque-off,
the firmware notes and the two boot remedies. **Reworded** where the driver's text names a bench tool, an
environment variable or a Python exception: ``mode``, ``phase``, ``window`` and the angular-resolution
note keep their first clause and end in ``REPROVISION_DE``; ``read_failed`` drops only the exception
text and keeps the cabling remedy (FX-E7). ``edge_at_boot`` and ``band`` keep the self-healing tail:
the board re-probes every second and the engine energises again by itself when the probe heals (main
spec §8.3), so the environment does go on by itself. Everything else is new and held to the German
lint of ``.github/scripts/german_detail_lint.py`` (real umlauts, never an English sentence).

Parameters (each sentence reads exactly these): lists of servo ids print as the driver prints them
(``[1, 2]``); a joint is its number 1–6; decimals carry a German comma.
"""

from __future__ import annotations

from . import codes
from .arm_spec_gen import COLLISION_PAYLOAD_G

REPROVISION_DE = "Bitte EduBotics kontaktieren: der Arm muss neu provisioniert werden."
SUPPORT_DE = ("Der Roboterarm hat eine Anfrage abgelehnt, die nicht zu seiner Firmware passt. "
              "Bitte EduBotics kontaktieren.")
# The leader's servos may have the follower's 12 V at that moment, and a hand goes to the plugs next. The follower may still hold
# itself up (a board that restarted under a held arm), and falls with its supply.
SWAPPED_DE = ("Leader- und Follower-Arm sind vertauscht angeschlossen. Bitte zuerst den Follower-Arm festhalten und das "
              "12-V-Netzteil des Follower-Arms ausschalten: Es kann die Motoren des Leader-Arms zerstören. Danach die "
              "Motorkabel richtig stecken: den Follower-Arm an die Steuerplatine, den Leader-Arm an seinen USB-Adapter. "
              "Erst dann das Netzteil wieder einschalten.")
TORQUE_OFF_FAILED_DE = (
    "[FEHLER] Das Abschalten des Drehmoments ist FEHLGESCHLAGEN — der Arm kann unter Strom stehen und "
    "sich jederzeit bewegen. Bitte sofort das 12-V-Netzteil des Arms ausschalten, bevor Sie den Arm "
    "anfassen!")
# The leader's own supply (LEADER-DESIGN-O4.md §8.1). Its voltage is always said: a V1 follower on the plain adapter takes 12 V on
# the same round plug, and that destroys the leader's servos. So the other one is always „12-V-Netzteil des Follower-Arms“.
LEADER_SUPPLY_DE = "6-V-Netzteil (runder Stecker)"
ANGULAR_RESOLUTION_SINGLE_TURN = 1

# Status bits of a servo, as the driver's bus module names them (0x10 deliberately unnamed there).
ERROR_BITS_DE = (
    (0x01, "Spannungsfehler"),
    (0x02, "Winkel-Sensorfehler"),
    (0x04, "Überhitzung"),
    (0x08, "Überstrom"),
    (0x20, "Überlast"),
)
_KNOWN_ERROR_BITS = 0
for _bit, _name in ERROR_BITS_DE:
    _KNOWN_ERROR_BITS |= _bit
del _bit, _name
FIRMWARE_SUSPECT_VERSIONS = frozenset({(3, 9)})

BOOT_PHYSICAL_REMEDY_DE = {
    "edge": (
        "[FEHLER] Grundstellungs-Fahrt entfällt: ein Gelenk steht am Rand des Positionsbereichs (siehe "
        "Meldung darüber). Bitte das Gelenk von Hand zurück Richtung Mitte drehen und die Umgebung neu "
        "starten."),
    "wrongway": (
        "[FEHLER] Grundstellungs-Fahrt entfällt: ein Gelenk wäre in die falsche Richtung losgefahren und "
        "wurde sofort wieder stromlos geschaltet (siehe Meldung darüber). Der Arm ist jetzt weich. Bitte "
        "das Gelenk von Hand ein Stück Richtung Mitte drehen und die Umgebung neu starten."),
}


def describe_error_bits(error: int) -> str:
    """The set status flags in German, every bit the table cannot name by its value (the driver's rule)."""
    names = [name for bit, name in ERROR_BITS_DE if error & bit]
    unnamed = error & ~_KNOWN_ERROR_BITS
    if unnamed:
        names.append(f"unbekanntes Statusbit {unnamed:#04x}")
    return ", ".join(names)


def _decimal(value, digits: int = 1) -> str:
    return f"{float(value):.{digits}f}".replace(".", ",")


# ── ported (driver functions) ───────────────────────────────────────────────
def _edge(offenders, self_healing: bool) -> str:
    which = ", ".join(f"Gelenk {sid} (Tick {tick})" for sid, tick in offenders)
    verb = "steht" if len(offenders) == 1 else "stehen"
    tail = "Die Umgebung startet dann von selbst weiter." if self_healing else "Danach erneut versuchen."
    return (
        f"[FEHLER] {which} {verb} genau am Rand des Positionsbereichs (±180°). "
        "Das Drehmoment wird NICHT eingeschaltet: der Servo würde von dort aus "
        "in die falsche Richtung losfahren (bis zu einer ganzen Umdrehung). "
        "Bitte das Gelenk von Hand ein Stück Richtung Mitte zurückdrehen (etwa "
        f"10° genügen). {tail}")


def _wrongway(offenders, torque_off_ok: bool = True) -> str:
    which = ", ".join(f"Gelenk {sid} (Ziel {goal}, Ist {present})" for sid, goal, present, _error in offenders)
    verb = "wäre" if len(offenders) == 1 else "wären"
    tail = ("Das Drehmoment wurde sofort wieder ausgeschaltet — der Arm ist jetzt weich und sackt zusammen."
            if torque_off_ok else
            "Das Abschalten des Drehmoments ist FEHLGESCHLAGEN — bitte sofort das 12-V-Netzteil des Arms "
            "ausschalten!")
    return (
        f"[FEHLER] {which} {verb} in die falsche Richtung losgefahren — fast "
        f"eine ganze Umdrehung statt weniger Grad. {tail} Bitte das Gelenk von "
        "Hand ein Stück Richtung Mitte drehen (etwa 10° genügen), dann erneut "
        "versuchen.")


def _read_after_energise(missing, torque_off_ok: bool = True) -> str:
    tail = ("Das Drehmoment wurde sofort wieder ausgeschaltet." if torque_off_ok
            else "Das Abschalten des Drehmoments ist FEHLGESCHLAGEN — bitte sofort das 12-V-Netzteil des Arms "
                 "ausschalten!")
    return (
        f"[FEHLER] Servo(s) {missing} haben direkt nach dem Einschalten des "
        f"Drehmoments nicht mehr geantwortet. {tail} Bitte Kabel und "
        "12-V-Versorgung prüfen, dann die Umgebung neu starten.")


def _format_firmware(major: int, minor: int) -> str:
    return f"{int(major)}.{int(minor)}"


def _firmware_notes(versions) -> list:
    """The driver's ``firmware_fingerprint_notes``: one line for a mixed bus, one for a suspect version."""
    if not versions:
        return []
    notes = []
    listed = ", ".join(f"Servo {sid}: {_format_firmware(*versions[sid])}" for sid in sorted(versions))
    if len(set(versions.values())) > 1:
        notes.append(
            f"[WARNUNG] Die Servos haben UNTERSCHIEDLICHE Firmware-Versionen ({listed}). Vermutlich wurde ein "
            "Servo getauscht. Der Arm läuft weiter, kann sich aber anders verhalten als bei der "
            "Provisionierung — bitte beim Support melden, falls Bewegungen ungewöhnlich sind.")
    suspect = sorted(sid for sid, ver in versions.items() if tuple(ver) in FIRMWARE_SUSPECT_VERSIONS)
    if suspect:
        vers = ", ".join(sorted({_format_firmware(*versions[sid]) for sid in suspect}))
        notes.append(
            f"[WARNUNG] Servo(s) {suspect} melden Firmware {vers}. Für diese Version gibt es einen einzelnen, "
            "unbestätigten Fremdbericht über Lesefehler am Servo-Bus. Der Arm läuft normal weiter; NUR falls "
            "gehäuft Lesefehler auftreten, ist ein Firmware-Update mit dem Feetech-Werkzeug eine der "
            "möglichen Ursachen.")
    return notes


def _fw_note(versions=None, resolution=None) -> str:
    """The firmware notes of the board's probe: the angular-resolution note (reworded) first, then the
    firmware notes, one line each, as the driver emits them."""
    lines = []
    if resolution:
        which = ", ".join(f"Servo {sid}: {value}" for sid, value in resolution)
        lines.append(
            f"[WARNUNG] Winkelauflösung (Register 30) ist nicht 1 ({which}). "
            f"Erwartet ist {ANGULAR_RESOLUTION_SINGLE_TURN}. Damit können alle "
            "Winkel des Arms falsch skaliert sein. Der Arm startet trotzdem. " + REPROVISION_DE)
    lines += _firmware_notes(versions)
    if not lines:
        raise ValueError("fw_note needs versions or resolution with something to report")
    return "\n".join(lines)


# ── reworded and new, with parameters ───────────────────────────────────────
def _health_warn(kind: str, sid, temp=None, amps=None, volts=None) -> str:
    if kind == "temperature":
        return (f"[WARNUNG] Servo {sid} ist heiß ({temp} °C). Bitte den Arm ablegen und abkühlen lassen.")
    if kind == "current":
        return (f"[WARNUNG] Servo {sid} zieht seit über zehn Sekunden viel Strom ({_decimal(amps)} A). "
                "Bitte den Arm entlasten.")
    if kind == "voltage":
        return (f"[WARNUNG] Die Versorgungsspannung ist niedrig ({_decimal(volts)} V). "
                "Bitte das 12-V-Netzteil des Follower-Arms prüfen.")
    raise ValueError(f"health_warn kind {kind!r}")


def _safety_eeprom(sid, reg, read, expected) -> str:
    return (f"[FEHLER] Servo {sid}: Sicherheitswert im EEPROM (Register {reg}) ist {read} statt {expected} — "
            "dieser Arm ist nicht korrekt provisioniert. Bitte EduBotics kontaktieren.")


def _provision_fault(probe_code=None, **params) -> str:
    """The board's ``provision_fault`` refusal speaks with its probe sub-code's sentence (main spec §8.3)."""
    if probe_code is None:
        return "[FEHLER] Der Arm ist nicht korrekt eingerichtet. Bitte EduBotics kontaktieren."
    return sentence(probe_code, **params)


def _dfu_state(silent=None) -> str:
    """An update beside an arm that is not limp; with ``silent`` (servo ids): of which the board cannot know it. The one
    board with a firmware is the follower's (the leader hangs on a plain adapter), so an update speaks of that arm alone
    and names it: next to it stands a leader, whose supply is another one."""
    if not silent:
        return ("Die Firmware kann nur aktualisiert werden, wenn der Follower-Arm abgelegt und weich ist. Bitte den "
                "Follower-Arm ablegen, sein Drehmoment ausschalten und es erneut versuchen. Das 12-V-Netzteil des "
                "Follower-Arms bleibt dabei eingeschaltet.")
    return ("Die Firmware kann nur aktualisiert werden, wenn der Follower-Arm abgelegt und weich ist. Ob er weich ist, weiß "
            f"seine Steuerplatine gerade nicht: Servo(s) {', '.join(str(sid) for sid in silent)} antworten nicht mehr. Bitte "
            "das 12-V-Netzteil des Follower-Arms und seine Servokabel prüfen und es erneut versuchen. Hilft das nicht, bitte "
            "den Follower-Arm ablegen, ihn ganz ausschalten (sein Netzteil und sein USB-Kabel) und wieder einschalten.")


def _dfu_unconfirmed(probe_code=None, **params) -> str:
    """A new firmware that runs and is not confirmed yet; with ``probe_code``: because the arm answers worse than before
    the update."""
    if probe_code is None:
        return ("Auf dem Follower-Arm wartet noch eine neue Firmware auf ihre Bestätigung. Bitte den Follower-Arm "
                "ablegen, ihn ganz ausschalten (sein Netzteil und sein USB-Kabel), wieder einschalten und es dann erneut "
                "versuchen.")
    return ("Die neue Firmware läuft, ist aber noch nicht übernommen, weil der Follower-Arm seit der Aktualisierung einen "
            f"Fehler meldet: {sentence(probe_code, **params)} Bleibt der Fehler, bitte den Follower-Arm ablegen und ganz "
            "ausschalten (sein Netzteil und sein USB-Kabel). Danach arbeitet er wieder mit der bisherigen Firmware.")


_SENTENCES = {
    # refusals 1–43
    "torque_off": "[WARNUNG] Trajektorie verworfen: Drehmoment ist aus (Hand-Führung aktiv?).",
    "bus_fault": "[WARNUNG] Trajektorie verworfen: Servobus antwortet nicht (siehe Fehlermeldung oben).",
    "bad_mode": ("Der Roboterarm ist gerade in einer anderen Betriebsart und kann diesen Befehl jetzt nicht "
                 "ausführen."),
    "out_of_window": ("Ein Wert des Befehls liegt außerhalb des erlaubten Bereichs; der Befehl wurde nicht "
                      "ausgeführt."),
    "time_order": ("Die Zeitpunkte der Bewegung passen nicht zur laufenden Bewegung; sie wurde nicht "
                   "ausgeführt."),
    "queue_full": "Der Bewegungsspeicher des Roboterarms ist voll; die Bewegung wurde verworfen.",
    "collision_latched": ("[STOPP] Nach einer Kollision bewegt sich der Arm erst wieder, wenn der Roboter neu "
                          "aktiviert wird."),
    "latched": "Der Arm hat angehalten und bewegt sich erst wieder, wenn der Roboter neu aktiviert wird.",
    "stopped_since": ("Der Arm hat inzwischen angehalten oder ist neu gestartet. Bitte auf der Startseite „Roboter "
                      "aktivieren“ drücken."),
    "edge": lambda offenders: _edge(offenders, self_healing=False),
    "read": lambda missing: (
        f"[FEHLER] Servo(s) {missing} antworten nicht — das Drehmoment "
        "wird NICHT eingeschaltet (der Arm würde sonst zu einer "
        "veralteten Zielposition fahren). Bitte Kabel und "
        "12-V-Versorgung prüfen, dann die Umgebung neu starten."),
    "wrongway": _wrongway,
    "read_after_energise": _read_after_energise,
    "provision_fault": _provision_fault,
    "not_probed": ("Die Steuerplatine prüft gerade noch die Servos. Bitte einen Moment warten und es erneut "
                   "versuchen."),
    "not_limp": "Das geht nur, solange der Arm weich ist. Bitte zuerst das Drehmoment ausschalten.",
    "not_unlocked": ("Die Einrichtungsfunktion der Steuerplatine ist nicht freigeschaltet. Bitte EduBotics "
                     "kontaktieren."),
    "bad_signature": "Diese Firmware ist nicht von EduBotics signiert und wird nicht aufgespielt.",
    "downgrade": "Diese Firmware ist älter als die auf dem Arm. Ältere Firmware wird nicht aufgespielt.",
    "busy": ("Die Steuerplatine des Arms ist gerade beschäftigt. Bitte einen Moment warten und es erneut "
             "versuchen."),
    "session": "Die Verbindung zur Steuerplatine wurde gerade neu aufgebaut. Bitte es erneut versuchen.",
    "config_loosen": "Diese Einstellung kann während einer Sitzung nur strenger werden, nicht lockerer.",
    "bad_length": SUPPORT_DE,
    "unknown_type": SUPPORT_DE,
    "dfu_state": _dfu_state,
    "dfu_sha_mismatch": ("Die Firmware ist bei der Übertragung beschädigt worden und wurde nicht aufgespielt. "
                         "Bitte die Aktualisierung erneut starten."),
    "dfu_signature": "Die Signatur der Firmware ist ungültig; die Firmware wurde nicht aufgespielt.",
    "dfu_offset": ("Die Firmware-Aktualisierung ist durcheinandergeraten und wurde abgebrochen. Bitte die "
                   "Aktualisierung erneut starten."),
    "passthrough_forbidden": "Dieser Zugriff auf die Servos ist nicht erlaubt.",
    "not_in_variant": SUPPORT_DE,
    "executing": "Der Arm führt gerade eine Bewegung aus. Bitte warten, bis sie beendet ist.",
    "app_too_old": "Die Firmware des Roboterarms ist neuer als diese App. Bitte die App aktualisieren.",
    "firmware_too_old": "Die Firmware des Roboterarms muss aktualisiert werden.",
    "torque_off_failed": TORQUE_OFF_FAILED_DE,
    "link_stale": ("Die Steuerung meldet sich gerade nicht beim Roboterarm. Bitte einen Moment warten und es "
                   "erneut versuchen."),
    "stop_key_held": ("Die Stopptaste (BOOT) auf der Steuerplatine ist noch gedrückt. Bitte die Taste "
                      "loslassen. Wenn sie nicht gedrückt ist: das USB-Kabel des Arms einmal aus- und wieder "
                      "einstecken."),
    "dfu_rejected": ("Diese Firmware-Version ist auf diesem Arm dreimal von selbst abgestürzt und wird nicht erneut "
                     "aufgespielt. Der Arm arbeitet mit der bisherigen Firmware weiter. Bitte die EduBotics-App "
                     "aktualisieren, sie bringt eine neuere Firmware mit. Gibt es noch keine neuere App, bitte "
                     "EduBotics kontaktieren."),
    "wrong_variant": SUPPORT_DE,
    "update_only_session": SUPPORT_DE,
    "challenge_expired": SUPPORT_DE,
    "dfu_unconfirmed": _dfu_unconfirmed,
    "dfu_image": "Diese Datei ist keine Firmware für diesen Roboterarm und wurde nicht aufgespielt.",
    "dfu_flash": ("Der Speicher der Steuerplatine lässt sich nicht beschreiben. Der Arm arbeitet mit der bisherigen "
                  "Firmware weiter. Bitte EduBotics kontaktieren."),
    # arm-link refusals 50–99
    "non_finite": "[WARNUNG] Trajektorie verworfen: nicht-endliche Werte (NaN/Inf) in den Zielpunkten.",
    "teleop_not_synced": ("Follower- und Leader-Arm stehen noch nicht gleich (Abweichung über 17°). Bitte den "
                          "Leader-Arm ruhig halten und die Teleoperation erneut starten."),
    "leader_absent": ("Der Leader-Arm wurde nicht gefunden. Bitte sein USB-Kabel und sein eigenes "
                      f"{LEADER_SUPPLY_DE} prüfen."),
    "leader_fingerprint": lambda sid: (
        f"Der Leader-Arm ist nicht korrekt eingerichtet (Servo {sid}). Bitte EduBotics kontaktieren."),
    "leader_torqued": ("Ein Servo des Leader-Arms ist bestromt, obwohl der Leader-Arm immer weich sein muss. "
                       f"Bitte sein eigenes {LEADER_SUPPLY_DE} kurz ausstecken und wieder einstecken."),
    "engine_silent": "Die Teleoperation wurde angehalten, weil die App nicht mehr reagiert hat.",
    "port_busy": ("Der Roboterarm wird gerade von einem anderen Programm oder einem anderen Windows-Konto "
                  "verwendet. Bitte dieses Programm schließen."),
    "no_board": "Es wurde kein EduBotics-Roboterarm gefunden. Bitte das USB-Kabel des Follower-Arms prüfen.",
    "multiple_followers": "Es sind zwei Follower-Arme angeschlossen. Bitte nur einen anschließen.",
    "follower_on_leader_port": SWAPPED_DE,
    "leader_on_follower_bus": SWAPPED_DE,
    "board_bus_silent": (
        "[FEHLER] Die Steuerplatine des Arms antwortet, aber kein Servo meldet sich. Ist das 12-V-Netzteil "
        "des Follower-Arms eingesteckt und eingeschaltet? Steht der kleine Schiebeschalter auf der Platine in der "
        "richtigen Stellung?"),
    "unconverted_follower": (
        "Dieser Arm hängt an einem einfachen USB-Adapter, oder der kleine Schiebeschalter auf der Steuerplatine "
        "steht noch in der Stellung zum Einrichten. Für die App braucht der Follower-Arm die "
        "EduBotics-Steuerplatine mit dem Schalter in der Betriebsstellung."),
    "bench_firmware": "Auf dem Roboterarm läuft eine Werkstatt-Firmware. Bitte EduBotics kontaktieren.",
    "ipc_version": "Die Armsteuerung passt nicht zu dieser App-Version. Bitte die App neu starten.",
    "teleop_prepare_stale": ("Die Vorbereitung der Teleoperation ist zu lange her. Bitte die Teleoperation "
                             "erneut starten."),
    "unknown_joints": lambda names: f"[WARNUNG] Trajektorie ohne bekannte Gelenknamen ignoriert (erhalten: {names}).",
    "time_range": "[WARNUNG] Trajektorie verworfen: sie ist länger als 71 Minuten.",
    "armlink_gone": "Die Verbindung zur Armsteuerung ist unterbrochen. Der Arm hält seine Stellung.",
    "schema_mismatch": SUPPORT_DE,
    "arm_spec_missing": (
        "Die Verbindung zur Steuerplatine des Roboterarms ist gestört: Eine wichtige Meldung der Platine ist "
        "mehrmals nicht angekommen. Bitte das USB-Kabel prüfen, den Arm neu einstecken und es noch einmal "
        "versuchen."),
    "traj_too_large": "[WARNUNG] Trajektorie verworfen: sie hat zu viele Punkte für die Übertragung.",
    "leader_out_of_range": lambda joint: (
        f"Der Leader-Arm steht außerhalb des Bereichs, den der Follower-Arm erreichen kann (Gelenk {joint}). "
        "Bitte den Leader-Arm in eine normale Stellung bringen und die Teleoperation erneut starten."),
    "fw_silent": ("Die neue Firmware hat sich nach dem Neustart nicht gemeldet. Auf dem Arm läuft wieder die bisherige. "
                  "Bitte die Aktualisierung später noch einmal versuchen. Kommt diese Meldung wieder, bitte "
                  "EduBotics kontaktieren."),
    "fw_arm_silent": ("Unter der neuen Firmware haben die Motoren des Follower-Arms nicht alle geantwortet. Auf ihm läuft "
                      "deshalb wieder die bisherige. Bitte das 12-V-Netzteil des Follower-Arms einschalten und "
                      "eingeschaltet lassen, die Kabel seiner Motoren prüfen und die Aktualisierung noch einmal starten."),
    "port_silent": ("Ein USB-Kabel am Roboterarm steckt in einer Buchse, die nicht antwortet. Bitte das "
                    "12-V-Netzteil des Follower-Arms prüfen und an seiner Steuerplatine die andere USB-C-Buchse "
                    "verwenden."),
    # events 100–199
    "link_lost": ("[FEHLER] Die Verbindung zum Roboterarm war länger als eine Sekunde unterbrochen. Der Arm "
                  "hat angehalten und hält seine Stellung."),
    "teleop_lost": ("[WARNUNG] Die Teleoperation wurde unterbrochen. Der Arm hält seine Stellung. Zum "
                    "Weitermachen die Teleoperation neu starten."),
    "setpoint_lost": ("[WARNUNG] Die Steuerung hat länger als eine Sekunde keine Befehle geschickt. Der Arm "
                      "hält seine Stellung."),
    "bus_fault_latched": lambda missing: (
        f"[FEHLER] Servo(s) {missing} liefern keine Daten mehr "
        "— Bewegungen sind gestoppt. Bitte Kabel und "
        "12-V-Versorgung prüfen, dann die Umgebung neu starten."),
    "bus_ok": "Servobus wieder erreichbar — Bewegungen sind wieder möglich.",
    "servo_torque_lost": lambda ids: (
        f"[FEHLER] Servo(s) {ids} haben ihr Drehmoment verloren (Stromversorgung kurz unterbrochen?). Der Arm "
        "hält an. Bitte das 12-V-Netzteil des Follower-Arms prüfen und den Arm neu aktivieren."),
    "servo_torque_unexpected": lambda ids: (
        f"[WARNUNG] Servo(s) {ids} melden eingeschaltetes Drehmoment, das die Steuerplatine nicht eingeschaltet "
        "hat."),
    "collision": lambda joints: (
        f"[STOPP] Kollision erkannt (Gelenk {joints}). Der Arm hat angehalten und hält seine Stellung; hat er etwas im Greifer, sinkt er "
        "dabei ein paar Zentimeter. Er bewegt sich erst wieder, wenn der Roboter neu aktiviert wird. "
        f"Bis {COLLISION_PAYLOAD_G} g hebt er überall; mit mehr kann es sein, dass er anhält oder weit ausgestreckt nachgibt."),
    "runaway_torque_off": lambda joint: (
        f"[FEHLER] Gelenk {joint} wurde weit über seinen Bewegungsbereich hinaus gedreht — von dort aus würde "
        "es in die falsche Richtung losfahren. Sein Drehmoment wurde sofort abgeschaltet, dieses Gelenk ist "
        "jetzt weich. Bitte das Gelenk von Hand zurück in seinen normalen Bereich drehen und den Arm neu "
        "aktivieren."),
    "tracking_stop": lambda joint: (
        f"[STOPP] Gelenk {joint} kommt seiner Zielstellung nicht nach (blockiert oder überlastet). Der Arm hat "
        "angehalten und hält seine Stellung."),
    "status_bits": lambda sid, error: (
        f"[WARNUNG] Servo {sid} meldet: {describe_error_bits(error)} (Status {error:#04x})."),
    "health_warn": _health_warn,
    "fw_note": _fw_note,
    "setpoint_refused": ("[WARNUNG] Der Roboterarm hat einen fehlerhaften Stellbefehl verworfen und hält die "
                         "letzte gültige Stellung; die Bewegung läuft mit dem nächsten Befehl weiter."),
    "leader_lost": ("Der Leader-Arm antwortet nicht mehr. Bitte sein USB-Kabel und sein eigenes "
                    f"{LEADER_SUPPLY_DE} prüfen."),
    "stop_key": ("[STOPP] Die Stopptaste (BOOT) auf der Steuerplatine wurde gedrückt. Der Arm hat angehalten "
                 "und hält seine Stellung. Zum Weitermachen den Roboter neu aktivieren."),
    "idle_torque_off": ("[WARNUNG] Der Arm war fünf Minuten lang ohne Verbindung zur App und wurde deshalb "
                        "stromlos geschaltet. Er kann dabei in sich zusammengesunken sein. Zum Weitermachen den "
                        "Roboter neu aktivieren."),
    "restart_hold": ("[WARNUNG] Die Steuerplatine des Arms ist neu gestartet, oder ein anderes Programm hat den Arm "
                     "eingeschaltet. Der Arm hält seine Stellung. Drücke auf der Startseite auf „Roboter aktivieren“, dann "
                     "geht es weiter."),
    "dfu_aborted": ("Die Firmware-Aktualisierung wurde abgebrochen. Der Arm arbeitet mit der bisherigen "
                    "Firmware weiter. Bitte die Aktualisierung erneut starten."),
    "traj_aborted": ("[WARNUNG] Die Bewegung wurde abgebrochen, weil ein Teil von ihr nicht beim Roboterarm "
                     "angekommen ist. Der Arm hält seine Stellung."),
    # probe sub-codes 200–219
    "missing": lambda missing: (
        f"[FEHLER] Servo(s) {missing} antworten nicht — bitte die "
        "Kabelverbindungen am Arm prüfen und die Umgebung neu starten."),
    "model": lambda wrong: (
        f"[FEHLER] Unerwartetes Servomodell am Bus: {wrong} — dieser "
        "Arm ist kein V1."),
    "read_failed": lambda sid: (
        f"[FEHLER] Servo {sid}: EEPROM-Kontrolle fehlgeschlagen — Verkabelung prüfen und erneut versuchen."),
    "mode": lambda sid, mode: (
        f"[FEHLER] Servo {sid}: Betriebsmodus {mode} statt "
        "Positionsmodus — dieser Arm ist nicht provisioniert. " + REPROVISION_DE),
    "phase": lambda sid: (
        f"[FEHLER] Servo {sid}: Multi-Turn-Modus aktiv "
        "(Phase-Bit 4) — Positionswerte laufen über und "
        "verfälschen die Kinematik. " + REPROVISION_DE),
    "window": lambda sid, lo, hi, lo_exp, hi_exp: (
        f"[FEHLER] Servo {sid}: EEPROM-Positionsgrenzen "
        f"[{lo}, {hi}] passen nicht zur erwarteten "
        f"Provisionierung [{lo_exp}, {hi_exp}]. " + REPROVISION_DE),
    "band": lambda sid, present, lo_exp, hi_exp: (
        f"[FEHLER] Servo {sid}: Gelenk steht bei {present} statt im "
        f"erwarteten Bereich [{lo_exp}, {hi_exp}] — vermutlich wurde "
        "es von Hand über den Anschlag hinaus gedreht. Bitte das "
        "Gelenk von Hand zurück in seinen normalen Bereich bewegen; "
        "die Umgebung startet dann von selbst weiter."),
    "edge_at_boot": lambda offenders: _edge(offenders, self_healing=True),
    "max_torque": _safety_eeprom,
    "protection_current": _safety_eeprom,
    "overload_torque": _safety_eeprom,
    "return_delay": _safety_eeprom,
    "response_level": _safety_eeprom,
    "all_silent": (
        "[FEHLER] Kein Servo antwortet. Ist das 12-V-Netzteil des "
        "Arms eingesteckt und eingeschaltet? (Der USB-Anschluss "
        "allein versorgt die Servos nicht.)"),
    "leader_ids_present": SWAPPED_DE,
    "extra_ids_present": lambda ids: (
        f"[FEHLER] Am Servobus des Arms antworten mehr Servos als erwartet (Servo(s) {ids}). Bitte nur die "
        "sechs Servos des Follower-Arms anschließen."),
    "torque_limit_ram": lambda sid, read: (
        f"Der Leader-Arm ist nicht weich geschaltet (Servo {sid}: Drehmomentgrenze im Arbeitsspeicher {read} "
        f"statt 0). Bitte sein eigenes {LEADER_SUPPLY_DE} kurz ausstecken und wieder einstecken."),
}

# Arm-link codes bp_schema does not number yet: displayed, answered by name.
PENDING_CODES: frozenset = frozenset()

# Keys that are not codes: the driver's boot remedies for the physical torque refusals.
EXTRA_KEYS = {
    "remedy_edge": BOOT_PHYSICAL_REMEDY_DE["edge"], "remedy_wrongway": BOOT_PHYSICAL_REMEDY_DE["wrongway"],
    "leader_silent": lambda sid: (                  # a leader_fingerprint of missing / read_failed, asked twice
        f"Servo {sid} des Leader-Arms antwortet nicht. Bitte prüfen, ob Kabel und Stecker dieses Servos fest sitzen, und "
        "es dann erneut versuchen."),
}


def keys() -> tuple:
    """Every key with a sentence: the displayed codes and ``EXTRA_KEYS``."""
    return tuple(_SENTENCES) + tuple(EXTRA_KEYS)


def sentence(code, **params) -> str:
    """The German sentence of ``code`` (a code number, a code name or a key of ``EXTRA_KEYS``) for
    ``params``. A not-displayed code has none (ValueError)."""
    if isinstance(code, str) and code in EXTRA_KEYS:
        return EXTRA_KEYS[code](**params) if callable(EXTRA_KEYS[code]) else EXTRA_KEYS[code]
    if isinstance(code, str) and code in PENDING_CODES and code not in codes.BY_NAME:
        return _SENTENCES[code]
    entry = codes.BY_VALUE.get(code) if isinstance(code, int) else codes.BY_NAME.get(code)
    if entry is None:
        raise KeyError(f"no such code: {code!r}")
    if not entry.displayed:
        raise ValueError(f"{entry.name} is never shown: it has no sentence")
    text = _SENTENCES[entry.name]
    if isinstance(text, str):
        if params:
            raise TypeError(f"{entry.name} takes no parameters")
        return text
    return text(**params)
