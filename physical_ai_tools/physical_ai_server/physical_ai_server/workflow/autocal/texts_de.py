#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Every sentence the automatic calibration shows a student or a teacher
(spec 40 S4, its table and the sentences defined beside their codes, and the
calibration service's few the spec does not word).

Verbatim, German, typographic quotes („…“, Rule §1). ``{…}`` are format
fields, filled by the helpers below. :data:`BY_CODE` maps a result code (a
mat-check refusal, an arm-check gate, a note) to its sentence.
"""

from __future__ import annotations

OK_DE = 'Kalibrierung in Ordnung.'
PROFILE_UNKNOWN_DE = ('Das Roboter-Abbild meldet nicht, welche Szenen-Kamera eingerichtet ist. '
                      'Bitte die Umgebung neu starten.')
CAMERA_NOT_TOWER_DE = ('Roboter Studio am echten Roboter braucht die Turm-Kamera (Turm-Kit). '
                       'Bitte in der Einrichtung „Turm-Kamera“ auswählen.')
DROOP_ABOVE_DESIGN_DE = ('Dieser Arm hängt etwas stärker durch als vorgesehen. Direkt neben der '
                         'ausgesparten Ecke der Matte kann der Roboter deshalb ein Greifen ablehnen.')
CAMERA_MISSING_DE = 'Die Turm-Kamera liefert kein Bild. Bitte das USB-Kabel der Kamera prüfen.'
IMAGE_SIZE_DE = 'Das Kamerabild passt nicht zur Kalibrierung (Bildgröße). Bitte die Umgebung neu starten.'
TOO_DARK_DE = 'Das Kamerabild ist zu dunkel. Bitte das Licht einschalten.'
WRONG_MAT_DE = ('Auf dem Tisch liegt die Matte des anderen Roboters. '
                'Bitte die Matte für diesen Roboter auflegen.')
TARGET_ATTACHED_DE = 'Am Greifer steckt noch das Kalibrier-Ziel. Bitte abnehmen.'
FIXTURE_HIDDEN_DE = 'Die beiden Marker neben dem Turm sind nicht zu sehen. Bitte nichts darauf abstellen.'
TAGS_HIDDEN_DE = 'Zu viele Marker der Matte sind verdeckt. Bitte die Matte frei räumen.'
NEEDS_ARM_CHECK_NONE_DE = 'Dieser Roboter ist noch nicht eingemessen. Bitte den Arm-Check starten.'
NEEDS_ARM_CHECK_CONTRACT_CHANGED_DE = ('Die gespeicherte Kalibrierung passt nicht mehr zu dieser Version. '
                                       'Bitte den Arm-Check starten.')
NEEDS_ARM_CHECK_CAMERA_MOVED_DE = 'Die Kamera wurde verdreht. Bitte den Arm-Check starten.'
NEEDS_ARM_CHECK_FIXTURE_CHANGED_DE = ('Die Marker neben dem Turm sitzen anders als beim letzten Arm-Check. '
                                      'Bitte den Arm-Check starten.')
TARGET_NOT_CONFIRMED_DE = 'Bitte das Kalibrier-Ziel vom Greifer abnehmen und bestätigen.'
# D84: a stored lens that no longer fits lands here too (step 2's drop rule answers first), hence the way out.
MAT_NOT_FLAT_DE = ('Die Matte liegt nicht flach. Bitte glatt auflegen und an den Ecken fixieren. '
                   'Hilft das nicht, bitte den Arm-Check starten.')
MAT_MISPLACED_DE = 'Die Matte liegt nicht an der Grundplatte an. Bitte bis zum Anschlag an die Grundplatte schieben.'
INCONSISTENT_DE = ('Das Kamerabild passt nicht zur gespeicherten Kalibrierung. Bitte prüfen, ob die Matte '
                   'flach liegt; sonst den Arm-Check starten.')
TOWER_DISPLACED_DE = ('Die Kamera sitzt nicht mehr an ihrem Platz am Turm oder ihr Objektiv wurde verdreht '
                      '(Abweichung {mm} mm). Bitte Turm und Objektiv prüfen und danach den Arm-Check starten.')
MAT_MOVED_DE = 'Matte verschoben – automatisch nachgeführt.'
CAMERA_FOLLOWED_DE = 'Kamera leicht verschoben – automatisch nachgeführt.'
TAG_DROPPED_DE = 'Ein Marker der Matte liegt nicht flach und wurde nicht verwendet.'

ARM_CHECK_RUNNING_DE = 'Arm-Check läuft: Pose {i} von {n}.'
TARGET_NOT_SEEN_DE = ('Das Kalibrier-Ziel ist nicht zu sehen. Bitte das Ziel auf den Greifer klipsen und '
                      'den Arm-Check neu starten.')
FOREIGN_TARGET_DE = 'Am Greifer steckt das Kalibrier-Ziel des anderen Roboters.'
TOO_FEW_POSES_DE = ('Der Arm-Check konnte zu wenige Posen auswerten ({k} von {n}). Bitte für gleichmäßiges '
                    'Licht sorgen, den Tisch frei räumen und den Arm-Check wiederholen.')
GATE_LENS_DE = 'Die Kamera konnte nicht genau genug vermessen werden. Bitte „Kamera von Hand vermessen“ starten.'
GATE_TOWER_DE = ('Die Kamera sitzt nicht an ihrem Platz am Turm oder schaut in die falsche Richtung. Bitte '
                 'prüfen, ob der Turm gerade steht und alle Teile ganz zusammengesteckt sind, und den '
                 'Arm-Check wiederholen.')
GATE_JOINT_DE = 'Ein Gelenk des Arms weicht zu stark von seiner Bauform ab. Bitte die Lehrkraft informieren.'
GATE_MOUNT_DE = ('Das Kalibrier-Ziel sitzt nicht richtig am Greifer. Bitte fest aufklipsen und den '
                 'Arm-Check wiederholen.')
GATE_MAT_DE = ('Die Matte liegt nicht an ihrem Platz oder nicht flach. Bitte an die Grundplatte schieben, '
               'glatt auflegen und den Arm-Check wiederholen.')
FIXTURE_LAYOUT_DE = ('Die beiden Marker neben dem Kameraturm liegen nicht wie vorgesehen. Bitte prüfen, ob '
                     'die Marker-Aufkleber in ihren Mulden kleben, und den Arm-Check wiederholen.')
GUARD_MARGIN_DE = ('Der Arm weicht zu stark von seiner Bauform ab – seine Beobachtungshaltung käme dem '
                   'Kameraturm zu nahe. Bitte den Zusammenbau des Arms prüfen.')
DROOP_WARNING_DE = ('Achtung: Der Arm erreicht seine Posen nicht genau (Abweichung {grad}° an Gelenk {n}): '
                    'Er hängt stark durch oder stößt irgendwo an. Greifen am äußeren Rand kann mehrere '
                    'Zentimeter danebengehen. Bitte Netzteil und Kabel des Arms prüfen, den Platz um den Arm '
                    'frei räumen und den Arm-Check wiederholen.')
REFINEMENT_WARNING_DE = ('Achtung: „{ziel}“ liegt am Rand des Arbeitsbereichs – der Arm trifft es nur auf '
                         'etwa {mm} mm genau.')
CONFIRM_TARGET_REMOVED_DE = 'Bitte das Kalibrier-Ziel jetzt vom Greifer abnehmen.'
TARGET_REMOVED_BUTTON_DE = 'Kalibrier-Ziel ist abgenommen'
STOPPED_DE = 'Arm-Check abgebrochen. Es wurde nichts gespeichert.'
HANDHELD_RUNNING_DE = ('Kamera von Hand vermessen: Foto {k} von {n}. Halte die Kamera-Tafel bitte ruhig – die '
                       'Fotos macht der Roboter selbst.')
# From the PHOTOS_REQUIRED-th photo on, the count is no longer the goal: the set waits only for the areas, tilts and
# distances still missing, and „Foto 21 von 21“ read as finished while it was not (2.41.4 on a real kit).
HANDHELD_RUNNING_ENOUGH_DE = ('Kamera von Hand vermessen: {k} Fotos – das sind genug. Was noch fehlt, zeigen die '
                              'Felder und Punkte ohne Haken. Halte die Kamera-Tafel bitte ruhig – die Fotos macht der '
                              'Roboter selbst.')
HANDHELD_DONE_DE = 'Kamera vermessen (Qualität: {quality}). Bitte jetzt den Arm-Check starten.'
HANDHELD_FAILED_DE = ('Die Kamera konnte nicht vermessen werden. Bitte „Kamera von Hand vermessen“ noch einmal '
                      'starten.')
# A Protokoll line, not a refusal: the arm check with the hand-measured lens held did not pass, the same photos
# solved with the lens free did, and that arm check was written (service._solve).
ARM_CHECK_LENS_FREED_DE = ('Die von Hand vermessene Kamera passte nicht ganz zu diesem Arm-Check – er hat die '
                           'Kamera deshalb selbst vermessen. Das Ergebnis ist gültig.')
LAST_RESULT_WARNING_DE = '[WARNUNG] Die Marker der Matte sind verdeckt – es gilt die letzte Prüfung.'
TRIM_SKIPPED_WARNING_DE = '[WARNUNG] Der Arm ist nicht genau angekommen – die Feinkorrektur wurde ausgelassen.'

# The calibration service's own sentences, which the spec does not word: a second start while an arm check (its
# program, its pose-1 way home or its solve) is under way, a check that failed for a reason of its own (logged
# in English), a start while the handheld step is under way, and the handheld step cancelled.
ARM_CHECK_BUSY_DE = 'Der Arm-Check läuft gerade – bitte warten, bis er fertig ist.'
CHECK_FAILED_DE = 'Die Kalibrierung konnte gerade nicht geprüft werden. Bitte noch einmal versuchen.'
HANDHELD_BUSY_DE = 'Die Kamera wird gerade von Hand vermessen – bitte zuerst fertig vermessen oder abbrechen.'
HANDHELD_STOPPED_DE = 'Vermessen der Kamera abgebrochen. Es wurde nichts gespeichert.'
# The hand-held lens step with the Kamera-Tafel (2.41.4, ``handheld.py``): the quality word of a passed solve, the
# reason of a failed one (the state's code stays ``handheld_failed``, its sentence says why), the solve that sends
# the student back for a few more photos, and the ONE hint line the robot chooses from what the last look saw
# (``handheld.Capture.hint``; the page shows it as it comes). The areas are named as the page draws them: the
# image cut into 4 columns and 3 rows; an edge is the board's edge in the picture that lies farther from the camera
# (the camera looks down, so farther is lower).
HANDHELD_QUALITY_DE = {'very_good': 'sehr gut', 'good': 'gut', 'sufficient': 'ausreichend'}
HANDHELD_FAILED_BY_REASON_DE = {
    'rms': ('Die Fotos waren zu unscharf. Bitte bei gutem Licht wiederholen und die Kamera-Tafel jeweils ruhig '
            'halten, bis das Foto gemacht ist.'),
    'not_flat': ('Die Kamera-Tafel ist nicht flach genug. Bitte flach auf feste Pappe kleben, nur am weißen Rand '
                 'halten und wiederholen.'),
    'lens': ('Die gemessenen Werte passen nicht zur Turm-Kamera. Bitte prüfen, ob die Turm-Kamera angeschlossen '
             'ist, und „Kamera von Hand vermessen“ wiederholen.'),
}
HANDHELD_NEEDS_MORE_DE = 'Ein paar Fotos passten nicht zu den anderen – bitte noch ein paar Fotos machen.'
HANDHELD_AREA_ROWS_DE = ('oben', 'Mitte', 'unten')
HANDHELD_AREA_COLS_DE = ('ganz links', 'links', 'rechts', 'ganz rechts')
HANDHELD_EDGES_DE = {'left': 'linke', 'right': 'rechte', 'top': 'obere', 'bottom': 'untere'}
# The ``photo`` hint from the PHOTOS_REQUIRED-th photo on (see HANDHELD_RUNNING_ENOUGH_DE).
HANDHELD_PHOTO_ENOUGH_DE = 'Foto {k} – gut! {next}'
# The table plan's spots (``handheld.SPOTS`` and ``RESERVE_SPOTS``), named as the student sees them: the side (the
# tower's or not), how the board lies or stands, which way it is turned and how far it leans back. The words follow
# from the geometry (test_the_labels_say_what_the_spot_is).
HANDHELD_SPOT_LABELS_DE = {
    'P1': 'Flach, neben dem Roboter auf der Seite ohne Turm',
    'P2': 'Stehend, Seite ohne Turm: Marker zur Kamera, steil',
    'P3': 'Stehend, Seite ohne Turm: etwas nach hinten gedreht, steil',
    'P4': 'Stehend, Seite ohne Turm: etwas zum Roboter gedreht, weit zurückgelehnt',
    'P5': 'Flach, neben dem Roboter auf der Turm-Seite',
    'P6': 'Stehend, Turm-Seite: etwas nach hinten gedreht, steil',
    'P7': 'Stehend, Turm-Seite: etwas zum Roboter gedreht, steil',
    'P8': 'Stehend, Turm-Seite: Marker zur Kamera, weit zurückgelehnt',
    'R1': 'Stehend, Seite ohne Turm: Marker zur Kamera, weit zurückgelehnt',
    'R2': 'Stehend, Turm-Seite: Marker zur Kamera, steil',
    'R3': 'Stehend, Turm-Seite: etwas zum Roboter gedreht, weit zurückgelehnt',
    'R4': 'Stehend, Turm-Seite: etwas nach hinten gedreht, weit zurückgelehnt',
}
HANDHELD_HINTS_DE = {
    'show_board': 'Halte die Kamera-Tafel ins Bild – bitte nur am weißen Rand.',
    'partial': 'Halte die ganze Tafel ins Bild und verdecke keine Marker mit den Fingern.',
    'hold_still': 'Bitte ruhig halten …',
    'blurred': 'Verwackelt – bitte noch einmal ruhig halten.',
    'same': 'Dieses Foto gibt es schon – halte die Tafel an eine andere Stelle oder schräger.',
    'unneeded': 'Dieses Foto hilft nicht mehr weiter – bitte dem nächsten Hinweis folgen.',
    'need_area': 'Schiebe die Tafel ins markierte Feld ({area}), bis ihre Marker es berühren.',
    'need_tilt': 'Halte die Tafel schräg: die im Bild {edge} Kante deutlich tiefer.',
    'need_near': 'Näher ran: Halte die Tafel höher, näher an die Kamera.',
    'need_far': 'Weiter weg: Halte die Tafel tiefer, näher zum Tisch.',
    'need_more': 'Noch {k} Fotos: Halte die Tafel an andere Stellen, auch schräg.',
    'complete': 'Fertig fotografiert – die Kamera wird jetzt vermessen, bitte kurz warten …',
    'photo': 'Foto {k} von {n} – gut! {next}',
    'needs_more': HANDHELD_NEEDS_MORE_DE,
    'no_picture': CAMERA_MISSING_DE,
    'image_size': IMAGE_SIZE_DE,
}

# The arm check starts only at the Grundstellung (verification finding X-TARGETSTART: the tower guard models the
# arm, never the clipped target, and from the observation pose the first leg drives the target through the tower
# column), and step ``home`` is the panel's way there: its refusal, its two answers.
ARM_CHECK_NEEDS_HOME_DE = ('Der Arm-Check startet nur aus der Grundstellung. Steckt das Kalibrier-Ziel schon am '
                           'Greifer, bitte zuerst abnehmen. Dann „Arm in die Grundstellung fahren“ drücken und das '
                           'Ziel erst dort aufklipsen.')
ARM_AT_HOME_DE = 'Der Arm steht bereits in der Grundstellung.'
ARM_GOING_HOME_DE = 'Der Arm fährt in die Grundstellung.'

# Skipping the arm check (owner request 2026-11-29, ``camera_only.py``): only the camera is measured, at the mat,
# with a measured lens; the arm is not. The warning while that is so (the panel's, and the Protokoll's at every
# real start; the numbers are the 2026-11-29 simulation's: grasp error p95 per kit median 6.5-7.6 mm, p90 about
# 10.5 mm, worst 17.7 mm, the fingertip up to 16 mm too low), the answer to the press, the refusal without a
# measured lens, the refusals worded for the skip where the arm check's own sentence would send the student to the
# arm check, and the refusal while a program runs.
ARM_CHECK_SKIPPED_DE = ('Ohne Arm-Check: Der Arm ist nicht eingemessen. Greifen geht meist bis 1 cm, im ungünstigen '
                        'Fall bis etwa 2 cm daneben (auch in der Höhe), und der Abstand zum Kameraturm ist weniger '
                        'gut abgesichert. Bitte den Arm-Check nachholen, sobald es geht.')
SKIP_DONE_DE = 'Kamera eingemessen – Roboter Studio läuft jetzt ohne Arm-Check.'
SKIP_NEEDS_LENS_DE = ('Ohne Arm-Check muss zuerst die Kamera von Hand vermessen werden – der Arm bewegt sich dabei '
                      'nicht. Bitte „Kamera von Hand vermessen“ starten.')
SKIP_MAT_NOT_FLAT_DE = ('Die Matte liegt nicht flach. Bitte glatt auflegen, an den Ecken fixieren und noch einmal '
                        'versuchen.')
SKIP_INCONSISTENT_DE = ('Das Kamerabild passt nicht zur Vermessung der Kamera. Bitte prüfen, ob die Matte flach '
                        'liegt; sonst „Kamera von Hand vermessen“ wiederholen.')
SKIP_FIXTURE_LAYOUT_DE = ('Die beiden Marker neben dem Kameraturm liegen nicht wie vorgesehen. Bitte prüfen, ob die '
                          'Marker-Aufkleber in ihren Mulden kleben, und noch einmal versuchen.')
SKIP_TOWER_DE = ('Die Kamera sitzt nicht an ihrem Platz am Turm oder schaut in die falsche Richtung. Bitte prüfen, ob '
                 'der Turm gerade steht und alle Teile ganz zusammengesteckt sind, und noch einmal versuchen.')
PROGRAM_RUNNING_DE = 'Stoppe zuerst dein Programm.'
SKIP_NOT_NEEDED_DE = 'Dieser Roboter ist eingemessen – ohne Arm-Check fortzufahren ist nicht nötig.'

# Result code (mat check refusal, arm-check gate, note) -> its sentence.
BY_CODE = {
    'ok': OK_DE,
    'profile_unknown': PROFILE_UNKNOWN_DE,
    'camera_not_tower': CAMERA_NOT_TOWER_DE,
    'camera_missing': CAMERA_MISSING_DE,
    'image_size': IMAGE_SIZE_DE,
    'too_dark': TOO_DARK_DE,
    'wrong_mat': WRONG_MAT_DE,
    'target_attached': TARGET_ATTACHED_DE,
    'fixture_hidden': FIXTURE_HIDDEN_DE,
    'tags_hidden': TAGS_HIDDEN_DE,
    'needs_arm_check/none': NEEDS_ARM_CHECK_NONE_DE,
    'needs_arm_check/contract_changed': NEEDS_ARM_CHECK_CONTRACT_CHANGED_DE,
    'needs_arm_check/camera_moved': NEEDS_ARM_CHECK_CAMERA_MOVED_DE,
    'needs_arm_check/fixture_changed': NEEDS_ARM_CHECK_FIXTURE_CHANGED_DE,
    'target_not_confirmed': TARGET_NOT_CONFIRMED_DE,
    'mat_not_flat': MAT_NOT_FLAT_DE,
    'mat_misplaced': MAT_MISPLACED_DE,
    'inconsistent': INCONSISTENT_DE,
    'tower_displaced': TOWER_DISPLACED_DE,
    'mat_moved': MAT_MOVED_DE,
    'camera_followed': CAMERA_FOLLOWED_DE,
    'tag_dropped': TAG_DROPPED_DE,
    'droop_above_design': DROOP_ABOVE_DESIGN_DE,
    'too_few_poses': TOO_FEW_POSES_DE,
    'lens': GATE_LENS_DE,
    'rms': GATE_LENS_DE,
    'tower': GATE_TOWER_DE,
    'joint': GATE_JOINT_DE,
    'mount': GATE_MOUNT_DE,
    'mat': GATE_MAT_DE,
    'fixture_layout': FIXTURE_LAYOUT_DE,
    'guard_margin': GUARD_MARGIN_DE,
    'target_not_seen': TARGET_NOT_SEEN_DE,
    'foreign_target': FOREIGN_TARGET_DE,
    'stopped': STOPPED_DE,
}

# The camera-only calibration's refusals (``camera_only.run``): its own sentence where the code's is the arm
# check's, else ``BY_CODE``'s.
SKIP_BY_CODE = {
    'mat_not_flat': SKIP_MAT_NOT_FLAT_DE,
    'inconsistent': SKIP_INCONSISTENT_DE,
    'fixture_layout': SKIP_FIXTURE_LAYOUT_DE,
    'tower': SKIP_TOWER_DE,
    'lens': GATE_LENS_DE,
    'no_lens': SKIP_NEEDS_LENS_DE,
}


def tower_displaced_de(mm: float) -> str:
    """:data:`TOWER_DISPLACED_DE` with the larger reading, one decimal with a
    German decimal comma (whole millimetres would print a refused 10.4 mm as
    „10 mm“, the bound itself)."""
    return TOWER_DISPLACED_DE.format(mm=f'{float(mm):.1f}'.replace('.', ','))


def too_few_poses_de(k: int, n: int) -> str:
    return TOO_FEW_POSES_DE.format(k=int(k), n=int(n))


def arm_check_running_de(i: int, n: int) -> str:
    return ARM_CHECK_RUNNING_DE.format(i=int(i), n=int(n))


def droop_warning_de(joint: int, deg: float) -> str:
    """The droop warning: ``joint`` 1-based, the deviation in whole degrees."""
    return DROOP_WARNING_DE.format(grad=int(round(float(deg))), n=int(joint))


def refinement_warning_de(ziel: str, mm: float) -> str:
    return REFINEMENT_WARNING_DE.format(ziel=ziel, mm=int(round(float(mm))))


def handheld_running_de(k: int, n: int) -> str:
    """The running step's sentence: photo ``k`` of ``n`` while fewer than ``n`` are taken, from then on
    :data:`HANDHELD_RUNNING_ENOUGH_DE` (the set then waits only for what is still missing)."""
    k, n = int(k), int(n)
    if k < n:
        return HANDHELD_RUNNING_DE.format(k=k, n=n)
    return HANDHELD_RUNNING_ENOUGH_DE.format(k=k)


def handheld_done_de(quality: str) -> str:
    """:data:`HANDHELD_DONE_DE` with the quality word of ``quality`` (``handheld.quality_of``)."""
    return HANDHELD_DONE_DE.format(quality=HANDHELD_QUALITY_DE[quality])


def handheld_area_de(area) -> str:
    """An image area ``(column, row)`` as the hint names it: „oben, ganz links“."""
    col, row = (int(v) for v in area)
    return f'{HANDHELD_AREA_ROWS_DE[row]}, {HANDHELD_AREA_COLS_DE[col]}'


def handheld_hint_de(code: str, **fields) -> str:
    """The hint line of a ``handheld.Capture.hint`` code; ``photo`` ends with the next need's own line and names
    the count („Foto k von n“) only while fewer than ``n`` (``handheld.PHOTOS_REQUIRED``) photos are taken."""
    if code == 'photo':
        nxt = fields.get('next') or ('complete', {})
        k, n = int(fields.get('k', 0)), int(fields.get('n', 0))
        template = HANDHELD_HINTS_DE['photo'] if k < n else HANDHELD_PHOTO_ENOUGH_DE
        return template.format(k=k, n=n, next=handheld_hint_de(nxt[0], **nxt[1]))
    if code == 'need_area':
        return HANDHELD_HINTS_DE[code].format(area=handheld_area_de(fields['area']))
    if code == 'need_tilt':
        return HANDHELD_HINTS_DE[code].format(edge=HANDHELD_EDGES_DE[fields['edge']])
    if code == 'need_more':
        return HANDHELD_HINTS_DE[code].format(k=int(fields['k']))
    return HANDHELD_HINTS_DE[code]


def skip_sentence_for(code: str) -> str:
    """The sentence of a camera-only refusal (:data:`SKIP_BY_CODE`, else :data:`BY_CODE`)."""
    return SKIP_BY_CODE.get(code) or BY_CODE[code]


def sentence_for(code: str, **fields) -> str:
    """The sentence of a code; a format field it names is filled from ``fields``."""
    text = BY_CODE[code]
    if code == 'tower_displaced':
        return tower_displaced_de(fields.get('mm', 0.0))
    if code == 'too_few_poses':
        return too_few_poses_de(fields.get('k', 0), fields.get('n', 0))
    return text
