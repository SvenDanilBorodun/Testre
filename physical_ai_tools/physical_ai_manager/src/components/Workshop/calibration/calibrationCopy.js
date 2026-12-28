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
  fixture_hidden:
    'Die beiden Marker neben dem Turm sind nicht zu sehen. Bitte nichts darauf abstellen und den Arm in '
    + 'die Grundstellung fahren.',
  tags_hidden: 'Zu viele Marker der Matte sind verdeckt. Bitte die Matte frei räumen.',
  'needs_arm_check/none': 'Dieser Roboter ist noch nicht eingemessen. Bitte den Arm-Check starten.',
  'needs_arm_check/contract_changed':
    'Die gespeicherte Kalibrierung passt nicht mehr zu dieser Version. Bitte den Arm-Check '
    + 'starten.',
  'needs_arm_check/other_arm':
    'Angeschlossen ist ein anderer Arm als beim letzten Arm-Check. Wurde er an diesem PC schon '
    + 'eingemessen, genügt es, die Umgebung zu stoppen und noch einmal zu starten. Sonst bitte den '
    + 'Arm-Check starten. Auch eine neue Steuerplatine zählt als anderer Arm.',
  'needs_arm_check/new_arm':
    'Für den angeschlossenen Arm wurde an diesem PC keine Kalibrierung gefunden, nur für einen anderen. '
    + 'Bitte den Arm-Check starten. Auch eine neue Steuerplatine zählt als anderer Arm.',
  'needs_arm_check/not_taken':
    'Die Kalibrierung dieses Roboters konnte nicht geladen werden. Warum, und was hilft, steht auf der '
    + 'Seite „System“.',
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
  tag_dropped: 'Mindestens ein Marker der Matte liegt nicht flach und wurde nicht verwendet.',
  zone_outside_window:
    'Ein Teil des Arbeitsbereichs liegt außerhalb des Bildausschnitts, den eine Aufnahme speichert. '
    + 'Würfel ganz am äußeren Rand sind in Aufnahmen nur teilweise zu sehen.',
  droop_above_design:
    'Dieser Arm hängt etwas stärker durch als vorgesehen. Direkt neben der ausgesparten Ecke der '
    + 'Matte kann der Roboter deshalb ein Greifen ablehnen.',
  too_few_poses:
    'Der Arm-Check konnte zu wenige Posen auswerten ({k} von {n}). Bitte für gleichmäßiges Licht '
    + 'sorgen, den Tisch frei räumen und den Arm-Check wiederholen.',
  pictures_late:
    'Von der Turm-Kamera kamen zu wenige Bilder: Nur {k} von {n} Posen ließen sich auswerten. '
    + 'Wahrscheinlich hatte der Rechner zu viel zu tun. Bitte andere Programme schließen und den '
    + 'Arm-Check wiederholen. Hilft das nicht, bitte das Kamerakabel prüfen.',
  lens:
    'Die Kamera konnte nicht genau genug vermessen werden. Bitte „Kamera mit der Tafel vermessen“ '
    + 'starten.',
  rms:
    'Die Kamera konnte nicht genau genug vermessen werden. Bitte „Kamera mit der Tafel vermessen“ '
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
  arm_check_saving: 'Der Arm-Check ist fertig. Das Ergebnis wird gespeichert …',
  confirm_target_removed: 'Bitte das Kalibrier-Ziel jetzt vom Greifer abnehmen.',
  check_failed: 'Die Kalibrierung konnte gerade nicht geprüft werden. Bitte noch einmal versuchen.',
  handheld_running:
    'Kamera mit der Tafel vermessen: Foto {k} von {n}. Lege die Tafel nacheinander auf die gezeigten '
    + 'Plätze – die Fotos macht der Roboter selbst.',
  handheld_done: 'Kamera vermessen (Qualität: {quality}). Bitte jetzt den Arm-Check starten.',
  handheld_failed:
    'Die Kamera konnte nicht vermessen werden. Bitte „Kamera mit der Tafel vermessen“ noch einmal starten.',
});

// „Kamera mit der Tafel vermessen“ (the Kamera-Tafel on the table): texts_de.HANDHELD_* byte for byte. The robot
// sends its hint line (`handheld.hint.message_de`) and its sentence with every state; these are the page's copy
// for a state that arrives without one. The area and edge names and HANDHELD_PHOTO_ENOUGH_DE are page-only: the
// KameraTafel view of a robot from 2.41.4 to 2.41.6 (its guided hand-held set) still names its areas with them.
export const HANDHELD_QUALITY_DE = Object.freeze({
  very_good: 'sehr gut',
  good: 'gut',
  sufficient: 'ausreichend',
});
export const HANDHELD_FAILED_BY_REASON_DE = Object.freeze({
  rms:
    'Die Fotos waren nicht scharf genug. Bitte für gutes Licht ohne Spiegelung auf der Tafel sorgen und '
    + '„Kamera mit der Tafel vermessen“ wiederholen.',
  not_flat: 'Die Kamera-Tafel ist nicht flach genug. Bitte flach auf feste Pappe kleben und wiederholen.',
  lens:
    'Die gemessenen Werte passen nicht zur Turm-Kamera. Bitte prüfen, ob die Turm-Kamera angeschlossen '
    + 'ist, und „Kamera mit der Tafel vermessen“ wiederholen.',
  too_few:
    'Es haben zu wenige Plätze geklappt. Bitte „Kamera mit der Tafel vermessen“ noch einmal starten und '
    + 'möglichst keinen Platz überspringen.',
});
export const HANDHELD_NEEDS_MORE_DE = 'Ein paar Fotos passten nicht zu den anderen – bitte diese Plätze noch einmal.';
// Every spot photographed (texts_de.HANDHELD_RUNNING_ENOUGH_DE): no count to reach any more, the solve runs.
export const HANDHELD_RUNNING_ENOUGH_DE = 'Kamera mit der Tafel vermessen: alle {k} Fotos sind gemacht – die Kamera '
  + 'wird jetzt vermessen, bitte kurz warten …';
// Page-only: the photo hint of a robot from 2.41.4 to 2.41.6 beyond its 15th photo.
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
  place_flat: 'Platz {k} von {n} – {label}. Lege die Tafel flach in den leuchtenden Rahmen, Marker nach oben.',
  place_stand:
    'Platz {k} von {n} – {label}. Stelle die Tafel mit der langen Kante in den leuchtenden Rahmen, '
    + 'Marker zur Kamera, und stütze sie hinten ab (ein Buch, ein Mäppchen oder ein Finger oben am '
    + 'Rand).',
  partial: 'Die Kamera sieht nur einen Teil der Tafel – lege sie ganz in den Rahmen und verdecke keine Marker.',
  plate_seen: 'Das ist das Kalibrier-Ziel vom Greifer – für diesen Schritt brauchst du die Kamera-Tafel.',
  close: 'Fast – schiebe oder drehe die Tafel noch etwas, bis die Marker grün werden.',
  in_place: 'Passt! Das Foto kommt gleich …',
  photo: 'Foto {k} von {n} – gut! {next}',
  unsharp:
    'Das Foto war nicht scharf – gleich noch ein Versuch. Mehr Licht hilft, Spiegelungen auf der Tafel '
    + 'stören.',
  unsharp_skip: 'Hier gelingt kein scharfes Foto – drücke „Diesen Platz überspringen“.',
  skipped: 'Platz übersprungen. {next}',
  needs_more: 'Ein paar Fotos passten nicht zu den anderen – bitte diese Plätze noch einmal.',
  complete: 'Fertig fotografiert – die Kamera wird jetzt vermessen, bitte kurz warten …',
  no_picture: 'Die Turm-Kamera liefert kein Bild. Bitte das USB-Kabel der Kamera prüfen.',
  image_size: 'Das Kamerabild passt nicht zur Kalibrierung (Bildgröße). Bitte die Umgebung neu starten.',
});

// The live picture's topic (autocal/service.py PREVIEW_TOPIC): the page streams only this one.
export const CALIBRATION_PREVIEW_TOPIC = '/edubotics/calibration_preview';

// The codes the robot sends as NOTES beside a state (never a state's own code).
export const CALIBRATION_NOTE_CODES = Object.freeze(['mat_moved', 'camera_followed', 'tag_dropped',
  'droop_above_design', 'zone_outside_window']);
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
  HANDHELD_START: 'Kamera mit der Tafel vermessen',
  HANDHELD_CANCEL: 'Abbrechen',
  // A robot from before 2.41.4 (no live picture): its step still uses the clip-on target.
  HANDHELD_HINT: 'Halte das Kalibrier-Ziel ruhig in jeden Bildbereich – einmal nah und einmal weiter weg.',
  HANDHELD_GRID: 'Erfasste Bildbereiche',
  HANDHELD_CELL_NEAR: 'nah',
  HANDHELD_CELL_FAR: 'weiter weg',
  // The Kamera-Tafel held in front of the camera (a robot from 2.41.4 to 2.41.6): the live picture, its areas, the
  // progress.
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
  // „Kamera mit der Tafel vermessen“: the board rests on the table at the spots the glowing frame shows.
  TABLE_INTRO: 'Die Tafel bleibt auf dem Tisch: Lege oder stelle sie nacheinander auf die Plätze, die der leuchtende '
    + 'Rahmen im Bild zeigt. Werden die Marker grün, macht der Roboter das Foto selbst. Der Arm bewegt sich nicht.',
  TABLE_PDF: 'Kamera-Tafel drucken (PDF)',
  TABLE_PDF_HINT: 'A4 quer, beliebige Größe, flach auf feste Pappe kleben.',
  TABLE_ROTATE: 'Bild drehen',
  TABLE_SKIP: 'Diesen Platz überspringen',
  TABLE_PLAN: 'Plätze für die Tafel',
  TABLE_GHOST: 'Hierhin kommt die Tafel',
  TABLE_SPOT_DONE: 'erledigt',
  TABLE_SPOT_SKIPPED: 'übersprungen',
  TABLE_SPOT_OPEN: 'noch offen',
  TABLE_SPOT_ACTIVE: 'jetzt',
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
  SKIP_NEEDS_LENS: 'Zuerst muss die Kamera mit der Tafel vermessen werden – der Arm bewegt sich dabei nicht. Die '
    + 'Kamera-Tafel bleibt dazu auf dem Tisch; der Roboter zeigt, wohin sie kommt.',
  SKIP_NEEDS_LENS_BELOW: 'Zuerst muss die Kamera mit der Tafel vermessen werden – der Arm bewegt sich dabei nicht '
    + '(„Kamera mit der Tafel vermessen“ unten).',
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
