// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.
//
// Every German string of the warning before a press that takes the arm's
// torque off (owner REL-Q1, 2026-12-20): whatever stops or restarts the robot
// environment switches the motors off and the arm falls. The wording family of
// the tower's „Stoppen" dialog (TowerHint/towerHintCopy.js). The Windows
// window's scan question says SCAN_DE word for word
// (gui/app/tower_stop_dialog.py::SCAN_FALLS_DE, tests/test_gui_arm_falls_warning.py).

export const ARM_FALLS_CANCEL_DE = 'Abbrechen';

// „Leader abschalten (Roboter Studio)": the arm container is recreated.
export const LEADER_OFF_TITLE_DE = 'Achtung: Beim Abschalten des Leaders wird der Arm weich';
export const LEADER_OFF_DE =
  'Der Roboterarm startet dafür neu: Die Motoren werden abgeschaltet und der Follower-Arm fällt. Halte ihn fest oder lege ihn vorher ab, keine Hand darunter.';
export const LEADER_OFF_ANYWAY_DE = 'Trotzdem abschalten';
// „Leader verbinden": said in its own confirmation („Leader-Arm wieder verbinden").
export const LEADER_ON_DE =
  'Beim Verbinden startet der Roboterarm neu: Die Motoren werden abgeschaltet und der Follower-Arm fällt. Halte ihn dabei fest, keine Hand darunter.';

// „Arme scannen" / „Arm scannen" while the robot environment runs.
export const SCAN_TITLE_DE = 'Achtung: Beim Scannen wird der Arm weich';
export const SCAN_DE =
  'Zum Scannen wird die Roboter-Umgebung gestoppt: Die Motoren werden abgeschaltet und der Arm fällt. Halte ihn fest oder lege ihn vorher ab, keine Hand darunter.';
export const SCAN_ANYWAY_DE = 'Trotzdem scannen';

// The native app's window: „Umgebung starten" and „Arme verbinden" while no
// environment runs and the arm is, or may be, under power. Neither press touches
// its motors; but whatever held it is gone, the board lets go of it by itself
// some minutes later, and neither press begins that time anew (spec B §8.5).
export const STATION_ARM_TITLE_DE = 'Achtung: Der Arm kann weich werden';
export const STATION_ARM_DE =
  'Der Roboterarm steht vielleicht noch unter Strom. Seine Motoren können sich jederzeit abschalten, dann fällt er. Halte ihn fest oder lege ihn vorher ab, keine Hand darunter.';
export const CONNECT_ANYWAY_DE = 'Trotzdem verbinden';
// „Daten zurücksetzen": it ends the environment, and the arm's power stays as it is.
export const STATION_RESET_DE =
  'Dabei wird die Roboter-Umgebung beendet, danach hält niemand mehr den Arm. Steht er unter Strom, kann er jederzeit weich werden, dann fällt er. Halte ihn danach fest oder lege ihn vorher ab, keine Hand darunter.';
// The station is gone, or hangs, and its environment ran when it last answered:
// then nobody else says that the arm may let go.
export const STATION_SILENT_ARM_DE =
  'EduBotics antwortet nicht mehr. Der Roboter kann sich noch bewegen: Fass ihn nicht an. Steht der Arm unter Strom, kann er jederzeit weich werden: keine Hand darunter.';

// „Jetzt aktualisieren" on the Orange Pi while the robot environment runs.
export const UPDATE_TITLE_DE = 'Achtung: Beim Aktualisieren wird der Arm weich';
export const UPDATE_DE =
  'Zum Aktualisieren wird die Roboter-Umgebung gestoppt: Die Motoren werden abgeschaltet und der Arm fällt. Halte ihn fest oder lege ihn vorher ab, keine Hand darunter.';
export const UPDATE_ANYWAY_DE = 'Trotzdem aktualisieren';

// „Daten zurücksetzen" on the Orange Pi while the robot environment runs: said
// in its own confirmation.
export const RESET_DE =
  'Dabei wird die Roboter-Umgebung gestoppt: Die Motoren werden abgeschaltet und der Arm fällt. Halte ihn vorher fest oder lege ihn ab, keine Hand darunter.';

// „Umgebung starten" on the Orange Pi while the arm container still runs and the
// rest of the environment does not (a crashed server): the start recreates it.
export const START_TITLE_DE = 'Achtung: Beim Starten wird der Arm weich';
export const START_DE =
  'Der Roboterarm läuft noch und startet dafür neu: Die Motoren werden abgeschaltet und der Arm fällt. Halte ihn fest oder lege ihn vorher ab, keine Hand darunter.';
export const START_ANYWAY_DE = 'Trotzdem starten';
