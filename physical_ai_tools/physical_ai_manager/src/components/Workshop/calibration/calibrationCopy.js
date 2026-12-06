/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */

// Every German string of Roboter Studio's calibration panel (spec 40 S8).
//
// CALIBRATION_SENTENCES_DE is the page's copy of the robot's own sentences —
// autocal/texts_de.py's BY_CODE plus the calibration service's codes — byte for
// byte, format fields ({mm}, {k}, {n}, {i}) included
// (robotis_ai_setup/tests/test_calibration_state_lockstep.py). The robot sends
// its sentence with every state (`message_de`); the copy speaks only when a
// state arrives without one. CALIBRATION_DE is the panel's own wording.

export const CALIBRATION_SENTENCES_DE = Object.freeze({
  ok: 'Kalibrierung in Ordnung.',
  profile_unknown:
    'Das Roboter-Abbild meldet nicht, welche Szenen-Kamera eingerichtet ist. Bitte die Umgebung '
    + 'neu starten.',
  camera_not_tower:
    'Roboter Studio am echten Roboter braucht die Turm-Kamera (Turm-Kit). Bitte in der '
    + 'Einrichtung „Turm-Kamera“ auswählen.',
  camera_missing: 'Die Turm-Kamera liefert kein Bild. Bitte das USB-Kabel der Kamera prüfen.',
  image_size: 'Das Kamerabild passt nicht zur Kalibrierung (Bildgröße). Bitte die Umgebung neu starten.',
  too_dark: 'Das Kamerabild ist zu dunkel. Bitte das Licht einschalten.',
  wrong_mat:
    'Auf dem Tisch liegt die Matte des anderen Roboters. Bitte die Matte für diesen Roboter '
    + 'auflegen.',
  target_attached: 'Am Greifer steckt noch das Kalibrier-Ziel. Bitte abnehmen.',
  fixture_hidden: 'Die beiden Marker neben dem Turm sind nicht zu sehen. Bitte nichts darauf abstellen.',
  tags_hidden: 'Zu viele Marker der Matte sind verdeckt. Bitte die Matte frei räumen.',
  'needs_arm_check/none': 'Dieser Roboter ist noch nicht eingemessen. Bitte den Arm-Check starten.',
  'needs_arm_check/contract_changed':
    'Die gespeicherte Kalibrierung passt nicht mehr zu dieser Version. Bitte den Arm-Check '
    + 'starten.',
  'needs_arm_check/camera_moved': 'Die Kamera wurde verdreht. Bitte den Arm-Check starten.',
  'needs_arm_check/fixture_changed':
    'Die Marker neben dem Turm sitzen anders als beim letzten Arm-Check. Bitte den Arm-Check '
    + 'starten.',
  target_not_confirmed: 'Bitte das Kalibrier-Ziel vom Greifer abnehmen und bestätigen.',
  mat_not_flat:
    'Die Matte liegt nicht flach. Bitte glatt auflegen und an den Ecken fixieren. Hilft das '
    + 'nicht, bitte den Arm-Check starten.',
  mat_misplaced:
    'Die Matte liegt nicht an der Grundplatte an. Bitte bis zum Anschlag an die Grundplatte '
    + 'schieben.',
  inconsistent:
    'Das Kamerabild passt nicht zur gespeicherten Kalibrierung. Bitte prüfen, ob die Matte flach '
    + 'liegt; sonst den Arm-Check starten.',
  tower_displaced:
    'Die Kamera sitzt nicht mehr an ihrem Platz am Turm oder ihr Objektiv wurde verdreht '
    + '(Abweichung {mm} mm). Bitte Turm und Objektiv prüfen und danach den Arm-Check starten.',
  mat_moved: 'Matte verschoben – automatisch nachgeführt.',
  camera_followed: 'Kamera leicht verschoben – automatisch nachgeführt.',
  tag_dropped: 'Ein Marker der Matte liegt nicht flach und wurde nicht verwendet.',
  droop_above_design:
    'Dieser Arm hängt etwas stärker durch als vorgesehen. Direkt neben der ausgesparten Ecke der '
    + 'Matte kann der Roboter deshalb ein Greifen ablehnen.',
  too_few_poses:
    'Der Arm-Check konnte zu wenige Posen auswerten ({k} von {n}). Bitte für gleichmäßiges Licht '
    + 'sorgen, den Tisch frei räumen und den Arm-Check wiederholen.',
  lens:
    'Die Kamera konnte nicht genau genug vermessen werden. Bitte „Kamera von Hand vermessen“ '
    + 'starten.',
  rms:
    'Die Kamera konnte nicht genau genug vermessen werden. Bitte „Kamera von Hand vermessen“ '
    + 'starten.',
  tower:
    'Die Kamera sitzt nicht an ihrem Platz am Turm oder schaut in die falsche Richtung. Bitte '
    + 'prüfen, ob der Turm gerade steht und alle Teile ganz zusammengesteckt sind, und den '
    + 'Arm-Check wiederholen.',
  joint: 'Ein Gelenk des Arms weicht zu stark von seiner Bauform ab. Bitte die Lehrkraft informieren.',
  mount:
    'Das Kalibrier-Ziel sitzt nicht richtig am Greifer. Bitte fest aufklipsen und den Arm-Check '
    + 'wiederholen.',
  mat:
    'Die Matte liegt nicht an ihrem Platz oder nicht flach. Bitte an die Grundplatte schieben, '
    + 'glatt auflegen und den Arm-Check wiederholen.',
  fixture_layout:
    'Die beiden Marker neben dem Kameraturm liegen nicht wie vorgesehen. Bitte prüfen, ob die '
    + 'Marker-Aufkleber in ihren Mulden kleben, und den Arm-Check wiederholen.',
  guard_margin:
    'Der Arm weicht zu stark von seiner Bauform ab – seine Beobachtungshaltung käme dem '
    + 'Kameraturm zu nahe. Bitte den Zusammenbau des Arms prüfen.',
  target_not_seen:
    'Das Kalibrier-Ziel ist nicht zu sehen. Bitte das Ziel auf den Greifer klipsen und den '
    + 'Arm-Check neu starten.',
  foreign_target: 'Am Greifer steckt das Kalibrier-Ziel des anderen Roboters.',
  stopped: 'Arm-Check abgebrochen. Es wurde nichts gespeichert.',
  arm_check_running: 'Arm-Check läuft: Pose {i} von {n}.',
  confirm_target_removed: 'Bitte das Kalibrier-Ziel jetzt vom Greifer abnehmen.',
  check_failed: 'Die Kalibrierung konnte gerade nicht geprüft werden. Bitte noch einmal versuchen.',
  handheld_running:
    'Kamera von Hand vermessen: Foto {k} von {n}. Halte die Kamera-Tafel bitte ruhig – die Fotos macht '
    + 'der Roboter selbst.',
  handheld_done: 'Kamera vermessen (Qualität: {quality}). Bitte jetzt den Arm-Check starten.',
  handheld_failed:
    'Die Kamera konnte nicht vermessen werden. Bitte „Kamera von Hand vermessen“ noch einmal starten.',
});

// The hand-held lens step with the Kamera-Tafel (2.41.4): texts_de.HANDHELD_* byte for byte. The robot sends its
// hint line (`handheld.hint.message_de`) and its sentence with every state; these are the page's copy for a state
// that arrives without one, and the names the picture's areas carry.
export const HANDHELD_QUALITY_DE = Object.freeze({
  very_good: 'sehr gut',
  good: 'gut',
  sufficient: 'ausreichend',
});
export const HANDHELD_FAILED_BY_REASON_DE = Object.freeze({
  rms:
    'Die Fotos waren zu unscharf. Bitte bei gutem Licht wiederholen und die Kamera-Tafel jeweils ruhig '
    + 'halten, bis das Foto gemacht ist.',
  not_flat:
    'Die Kamera-Tafel ist nicht flach genug. Bitte flach auf feste Pappe kleben, nur am weißen Rand '
    + 'halten und wiederholen.',
  lens:
    'Die gemessenen Werte passen nicht zur Turm-Kamera. Bitte prüfen, ob die Turm-Kamera angeschlossen '
    + 'ist, und „Kamera von Hand vermessen“ wiederholen.',
});
export const HANDHELD_NEEDS_MORE_DE = 'Ein paar Fotos passten nicht zu den anderen – bitte noch ein paar Fotos '
  + 'machen.';
// From the 15th photo on (texts_de.HANDHELD_RUNNING_ENOUGH_DE / HANDHELD_PHOTO_ENOUGH_DE): the count is no longer
// the goal, the set waits only for what is still missing („Foto 21 von 21“ read as finished while it was not).
export const HANDHELD_RUNNING_ENOUGH_DE = 'Kamera von Hand vermessen: {k} Fotos – das sind genug. Was noch fehlt, '
  + 'zeigen die Felder und Punkte ohne Haken. Halte die Kamera-Tafel bitte ruhig – die Fotos macht der Roboter '
  + 'selbst.';
export const HANDHELD_PHOTO_ENOUGH_DE = 'Foto {k} – gut! {next}';
export const HANDHELD_AREA_ROWS_DE = Object.freeze(['oben', 'Mitte', 'unten']);
export const HANDHELD_AREA_COLS_DE = Object.freeze(['ganz links', 'links', 'rechts', 'ganz rechts']);
export const HANDHELD_EDGES_DE = Object.freeze({
  left: 'linke',
  right: 'rechte',
  top: 'obere',
  bottom: 'untere',
});
export const HANDHELD_HINTS_DE = Object.freeze({
  show_board: 'Halte die Kamera-Tafel ins Bild – bitte nur am weißen Rand.',
  partial: 'Halte die ganze Tafel ins Bild und verdecke keine Marker mit den Fingern.',
  hold_still: 'Bitte ruhig halten …',
  blurred: 'Verwackelt – bitte noch einmal ruhig halten.',
  same: 'Dieses Foto gibt es schon – halte die Tafel an eine andere Stelle oder schräger.',
  unneeded: 'Dieses Foto hilft nicht mehr weiter – bitte dem nächsten Hinweis folgen.',
  need_area: 'Schiebe die Tafel ins markierte Feld ({area}), bis ihre Marker es berühren.',
  need_tilt: 'Halte die Tafel schräg: die im Bild {edge} Kante deutlich tiefer.',
  need_near: 'Näher ran: Halte die Tafel höher, näher an die Kamera.',
  need_far: 'Weiter weg: Halte die Tafel tiefer, näher zum Tisch.',
  need_more: 'Noch {k} Fotos: Halte die Tafel an andere Stellen, auch schräg.',
  complete: 'Fertig fotografiert – die Kamera wird jetzt vermessen, bitte kurz warten …',
  photo: 'Foto {k} von {n} – gut! {next}',
  needs_more: 'Ein paar Fotos passten nicht zu den anderen – bitte noch ein paar Fotos machen.',
  no_picture: 'Die Turm-Kamera liefert kein Bild. Bitte das USB-Kabel der Kamera prüfen.',
  image_size: 'Das Kamerabild passt nicht zur Kalibrierung (Bildgröße). Bitte die Umgebung neu starten.',
});

// The live picture's topic (autocal/service.py PREVIEW_TOPIC): the page streams only this one.
export const CALIBRATION_PREVIEW_TOPIC = '/edubotics/calibration_preview';

// The codes the robot sends as NOTES beside a state (never a state's own code).
export const CALIBRATION_NOTE_CODES = Object.freeze(['mat_moved', 'camera_followed', 'tag_dropped',
  'droop_above_design']);
export const CALIBRATION_NOTES_DE = Object.freeze(Object.fromEntries(
  CALIBRATION_NOTE_CODES.map((code) => [code, CALIBRATION_SENTENCES_DE[code]]),
));

// texts_de.DROOP_WARNING_DE ({grad} in whole degrees, {n} the joint, 1-based).
export const DROOP_WARNING_DE = 'Achtung: Der Arm erreicht seine Posen nicht genau (Abweichung {grad}° an Gelenk {n}): Er '
  + 'hängt stark durch oder stößt irgendwo an. Greifen am äußeren Rand kann mehrere Zentimeter '
  + 'danebengehen. Bitte Netzteil und Kabel des Arms prüfen, den Platz um den Arm frei räumen und '
  + 'den Arm-Check wiederholen.';

// texts_de.TARGET_REMOVED_BUTTON_DE.
export const TARGET_REMOVED_BUTTON_DE = 'Kalibrier-Ziel ist abgenommen';

// texts_de.ARM_CHECK_SKIPPED_DE: shown while the robot runs without an arm
// check (the robot's state `skip.active`); the Protokoll repeats it at every
// real program start.
export const ARM_CHECK_SKIPPED_DE = 'Ohne Arm-Check: Der Arm ist nicht eingemessen. Greifen geht meist bis 1 cm, im '
  + 'ungünstigen Fall bis etwa 2 cm daneben (auch in der Höhe), und der Abstand zum Kameraturm ist weniger gut '
  + 'abgesichert. Bitte den Arm-Check nachholen, sobald es geht.';

export const CALIBRATION_DE = Object.freeze({
  TITLE: 'Kalibrierung',
  CHECKING: 'Die Kalibrierung wird geprüft …',
  RECHECK: 'Erneut prüfen',
  RECHECKING: 'Wird geprüft …',
  ARM_CHECK_START: 'Arm-Check starten',
  ARM_CHECK_PREP_TITLE: 'Vor dem Arm-Check:',
  // The arm check starts only at the Grundstellung (X-TARGETSTART): the target
  // is clipped on there, never before.
  ARM_CHECK_PREP: Object.freeze([
    'Zuerst den Arm in die Grundstellung fahren (Knopf unten) – erst dann das Kalibrier-Ziel aufklipsen.',
    'Kalibrier-Ziel auf den Greifer aufklipsen.',
    'Tisch frei räumen.',
    '30 cm hinter dem Roboter frei lassen.',
    'Abstand halten – der Arm bewegt sich von selbst.',
  ]),
  // The button the robot's own refusal names (texts_de.ARM_CHECK_NEEDS_HOME_DE).
  ARM_CHECK_HOME: 'Arm in die Grundstellung fahren',
  COUNTDOWN: 'Der Arm bewegt sich in {s} s …',
  STOP: 'Stopp',
  ARM_CHECK_PROGRESS: 'Fortschritt des Arm-Checks',
  CAPTURED: '{k} Posen erfasst',
  HANDHELD_START: 'Kamera von Hand vermessen',
  HANDHELD_CANCEL: 'Abbrechen',
  // A robot from before 2.41.4 (no live picture): its step still uses the clip-on target.
  HANDHELD_HINT: 'Halte das Kalibrier-Ziel ruhig in jeden Bildbereich – einmal nah und einmal weiter weg.',
  HANDHELD_GRID: 'Erfasste Bildbereiche',
  HANDHELD_CELL_NEAR: 'nah',
  HANDHELD_CELL_FAR: 'weiter weg',
  // The Kamera-Tafel (2.41.4): the live picture, its areas, the progress.
  HANDHELD_INTRO: 'Halte die Kamera-Tafel vor die Kamera, nur am weißen Rand. Der Arm bewegt sich nicht. Der '
    + 'Roboter macht die Fotos selbst, sobald du die Tafel kurz ruhig hältst, und sagt dir, wohin als Nächstes.',
  HANDHELD_PICTURE: 'Was die Turm-Kamera sieht',
  HANDHELD_PICTURE_MISSING: 'Das Kamerabild kommt gerade nicht an.',
  HANDHELD_AREA_DONE: 'Feld {area}: fertig',
  HANDHELD_AREA_NEXT: 'Feld {area}: als Nächstes',
  HANDHELD_AREA_OPEN: 'Feld {area}: noch offen',
  HANDHELD_PHOTOS: 'Fotos: {k} von {n}',
  HANDHELD_PHOTOS_ENOUGH: 'Fotos: {k} – genug',
  HANDHELD_TILTS: 'Schräg gehalten',
  HANDHELD_TILT_EDGES: Object.freeze({ left: 'links tiefer', right: 'rechts tiefer', top: 'oben tiefer',
    bottom: 'unten tiefer' }),
  HANDHELD_NEAR: 'Nah: {k} von {n}',
  HANDHELD_FAR: 'Weit: {k} von {n}',
  DETAILS: 'Details',
  DETAIL_POSES: 'Ausgewertete Posen',
  DETAIL_RMS: 'Bildfehler',
  DETAIL_HOLDOUT: 'Bildfehler der Kontroll-Posen',
  DETAIL_P95: 'Genauigkeit (95 %)',
  DETAIL_TAGS: 'Marker der Matte',
  DETAIL_SHARPNESS: 'Schärfe',
  DETAIL_LENS_OFFSET: 'Abweichung der Kamera',
  DETAIL_LENS_ALONG: 'entlang der Blickrichtung',
  DETAIL_LENS_DRIFT: 'seit dem Arm-Check',
  NOTES: 'Hinweise',
  PROTOKOLL: 'Protokoll',
  BACK_TO_EDITOR: 'Weiter zum Editor',
  OFFLINE: 'Keine Verbindung zum Roboter.',
  PROGRAM_RUNNING: 'Stoppe zuerst dein Programm.',
  NO_ANSWER: 'Der Roboter hat nicht geantwortet. Bitte noch einmal versuchen.',
  TOOLBAR: 'Kalibrierung',
  TOOLBAR_TITLE: 'Kalibrierung prüfen oder den Arm-Check neu starten',
  // Skipping the arm check (owner request 2026-11-29): the camera is measured
  // at the mat, the arm is not. The risks are the simulation's (60 kits per
  // arm): grasps p95 per kit median 6.5–7.6 mm, worst 17.7 mm, the fingertip up
  // to 16 mm too low; the tower guard on its uncalibrated distance.
  SKIP_OPEN: 'Ohne Arm-Check fortfahren …',
  SKIP_TITLE: 'Ohne Arm-Check fortfahren?',
  SKIP_INTRO: 'Dabei bewegt sich der Arm nicht: Nur die Kamera wird an der Matte eingemessen, der Arm selbst bleibt '
    + 'unvermessen. Das hat Folgen:',
  SKIP_RISKS: Object.freeze([
    'Greifen ist ungenauer: meist bis 1 cm daneben, im ungünstigen Fall bis etwa 2 cm – auch in der Höhe. Beim '
      + 'Greifen oder Absenken kann der Greifer dann auf die Matte drücken.',
    'Der Abstand zum Kameraturm ist schwächer abgesichert: Die Schutzprüfung rechnet mit der Bauform des Arms statt '
      + 'mit seinen gemessenen Maßen. Ein Arm, der stärker davon abweicht, kann den Turm berühren.',
    'Ein Arm, der stark durchhängt, wird nicht erkannt, und die Feinkorrektur beim Greifen entfällt.',
    'Direkt neben dem Kameraturm lehnt der Roboter einige Bewegungen ab, die mit Arm-Check gingen.',
  ]),
  SKIP_LATER: 'Den Arm-Check kannst du jederzeit nachholen – hier unter „Kalibrierung“.',
  SKIP_NEEDS_LENS: 'Zuerst muss die Kamera von Hand vermessen werden – der Arm bewegt sich dabei nicht. Halte dazu '
    + 'die Kamera-Tafel (oder das Kalibrier-Ziel) in der Hand vor die Kamera.',
  SKIP_NEEDS_LENS_BELOW: 'Zuerst muss die Kamera von Hand vermessen werden – der Arm bewegt sich dabei nicht '
    + '(„Kamera von Hand vermessen“ unten).',
  SKIP_CONFIRM: 'Ich habe die Risiken verstanden.',
  SKIP_GO: 'Ohne Arm-Check fortfahren',
  SKIP_CANCEL: 'Abbrechen',
  SKIP_PENDING: 'Kamera wird eingemessen …',
});

/** `{name}` → fields[name], formatted German; an unknown field reads „–". */
export function fillDe(template, fields = {}) {
  return template.replace(/\{([a-z]+)\}/g, (_, name) => {
    const value = fields[name];
    return value === undefined || value === null || value === '' ? '–' : String(value);
  });
}
