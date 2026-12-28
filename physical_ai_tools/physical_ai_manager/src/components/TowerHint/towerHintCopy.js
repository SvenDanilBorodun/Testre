// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.
//
// Every German string of the V1's camera-tower hint (spec 40 WP-HINT, 52 §5.3,
// §5.4). The three hint sentences are the spec's, word for word; owner
// decision D88: every V1 tower sentence tells the student to lay the arm
// FORWARD, never to stand it up (a V1 standing straight up on the tower side
// is refused too). The stop sentence names the Startseite's „Grundstellung
// erneut anfahren“ (2026-12-20, RV2P-4): the spec's „Roboter Studio → Steuern
// → Grundstellung“ never existed; where the glide home is refused, the same
// card shows the hint's way to lay the arm forward.
//
// EACH SENTENCE IS SHOWN ONLY WHILE THE ROBOT'S OWN WORD MAKES IT TRUE
// (2026-12-25; TowerHint.jsx picks it, `__tests__/TowerHint.test.jsx` walks
// through every answer): that the arm lies too close to the tower needs a
// refused glide, that it falls to the tower a `back`. What nobody has said yet
// is said as not known, in words that are right for both directions.

// The Startseite, „Roboter aktivieren" (52 §5.3 (a), D88).
export const TOWER_HINT_ACTIVATE_DE =
  "Der Arm liegt so, dass er beim Aktivieren dem Kameraturm zu nahe käme. Lockere ihn, lege ihn nach vorne und setze ihn wieder fest – dann geht's los.";

// The same place while the robot cannot judge the way (`unjudgeable`: no
// reading of the arm, or one that cannot be right).
export const TOWER_HINT_UNJUDGED_DE =
  'Ob der Arm beim Aktivieren am Kameraturm vorbeikommt, lässt sich gerade nicht prüfen. Prüfe sein USB-Kabel und sein Netzteil. Hilft das nicht, lockere ihn, lege ihn nach vorne und setze ihn wieder fest.';

// Freeing the energised arm (52 §5.4): asked before /workshop/hand_guide(true).
export const TOWER_HINT_HOLD_DE = 'Halte den Arm mit einer Hand – gleich wird er weich.';
// While it is limp.
export const TOWER_HINT_LIMP_DE =
  'Der Arm ist jetzt weich. Lege ihn nach vorne und halte ihn dort – dann drücke „Arm festsetzen".';

export const TOWER_FREE_DE = 'Arm lockern';
export const TOWER_HOLDING_DE = 'Ich halte ihn';
export const TOWER_LOCK_DE = 'Arm festsetzen';
export const TOWER_FREEING_DE = 'Wird gelockert …';
export const TOWER_LOCKING_DE = 'Wird festgesetzt …';
export const TOWER_CANCEL_DE = 'Abbrechen';
// The robot's own answer is shown when it gave one; these when it did not.
export const TOWER_FREE_FAILED_DE = 'Der Arm konnte nicht gelockert werden.';
export const TOWER_LOCK_FAILED_DE = 'Der Arm konnte nicht festgesetzt werden.';
export const TOWER_UNREACHABLE_DE =
  'Der Roboter konnte nicht erreicht werden. Läuft die Umgebung noch?';

// Roboter Studio's home-glide prompt (52 §5.3 (b)).
export const TOWER_HINT_HOME_TITLE_DE = 'Die Grundstellung geht von hier aus nicht';
export const TOWER_HINT_HOME_DE =
  'Von hier würde die Fahrt in die Grundstellung dem Kameraturm zu nahe kommen. Bring den Arm erst mit „Steuern" nach vorne – dann geht die Grundstellung.';

// „Stoppen" on the Pi's System tab (52 §5.3 (c)), which switches the motors off.
export const TOWER_HINT_STOP_TITLE_DE = 'Achtung: Beim Stoppen wird der Arm weich';
export const TOWER_HINT_STOP_DE =
  'Beim Stoppen wird der Arm weich. Aus dieser Lage würde er nach hinten zum Kameraturm fallen. Fahre ihn zuerst auf der Startseite mit „Grundstellung erneut anfahren“ in die Grundstellung oder halte ihn beim Stoppen fest.';
export const TOWER_STOP_UNKNOWN_DE =
  'Beim Stoppen wird der Arm weich und fällt. Wohin, weiß EduBotics gerade nicht. Halte ihn beim Stoppen fest, keine Hand darunter.';
// The robot's word came while the question stood there.
export const TOWER_STOP_FORWARD_DE =
  'Beim Stoppen wird der Arm weich und fällt nach vorne. Halte ihn beim Stoppen fest, keine Hand darunter.';
export const TOWER_STOP_ANYWAY_DE = 'Trotzdem stoppen';

// The same press in the native app (title: armFallsCopy.js
// STATION_ARM_TITLE_DE). It leaves the arm's power as it is: from then on
// nobody holds the arm, and the board lets go of it within minutes (spec B
// §8.5). Whoever held it only „beim Stoppen" let go of a stiff arm. With the
// way to rest that C5-04 brings these sentences change.
export const STATION_STOP_BACK_DE =
  'Nach dem Stoppen hält niemand mehr den Arm. Steht er unter Strom, kann er jederzeit weich werden und würde aus dieser Lage nach hinten zum Kameraturm fallen. Bring ihn vorher auf der Startseite nach vorne oder halte ihn danach fest, bis er weich ist, keine Hand darunter.';
export const STATION_STOP_UNKNOWN_DE =
  'Nach dem Stoppen hält niemand mehr den Arm. Steht er unter Strom, kann er jederzeit weich werden und fallen. Wohin, weiß EduBotics gerade nicht. Halte ihn danach fest, bis er weich ist, keine Hand darunter.';
export const STATION_STOP_FORWARD_DE =
  'Nach dem Stoppen hält niemand mehr den Arm. Steht er unter Strom, kann er jederzeit weich werden und nach vorne fallen. Halte ihn danach fest, bis er weich ist, keine Hand darunter.';
