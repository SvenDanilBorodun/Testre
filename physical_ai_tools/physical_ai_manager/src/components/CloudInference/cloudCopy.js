// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.

// Every German sentence of the Inferenz page's cloud target (Cloud-Inferenz,
// spec §6.7), in one table. German UI, English code (CLAUDE.md Rule §1): real
// umlauts, typographic quotes. Placeholders `{name}` are filled by `fill`.
//
// The robot's own sentences (a refused start, the end of a run) come from the
// robot verbatim; the cloud API's refusals from its German `detail`. This table
// holds only what the page itself says.

export const cloudCopy = {
  target: { cloud: 'In der Cloud' },
  disabled: {
    not_configured: 'Die Cloud-Inferenz ist in dieser Version nicht eingerichtet.',
    no_robot: 'Roboter nicht verbunden. Starte zuerst die Umgebung.',
    not_inferable: 'Dieser Roboter kann keine trainierten Modelle ausführen.',
    old_image: 'Roboter-Software aktualisieren, um die Cloud-Inferenz zu nutzen.',
  },
  panel: {
    title: 'Modell in der Cloud ausführen',
    intro: 'Dein Modell läuft auf einer Cloud-GPU, dein Roboter bleibt hier. Es wird nichts heruntergeladen.',
    privacy: 'Während des Laufs gehen Kamerabilder und Gelenkwerte verschlüsselt an eine GPU in einem EU-Rechenzentrum. Sie werden dort nur im Arbeitsspeicher verarbeitet und nicht gespeichert.',
    start: 'In der Cloud starten',
    // Above the start key: a model started where its last run ended does its task
    // far less often than from the pose its recordings began in.
    startPose: 'Stelle den Arm zuerst so hin, wie er am Anfang deiner Aufnahmen stand.',
    starting: 'Wird gestartet …',
    stop: 'Stoppen',
    stopping: 'Wird gestoppt …',
    runningElsewhere: 'Auf dem Roboter läuft gerade eine Inferenz.',
    chooseModel: 'Wähle zuerst ein Modell.',
    preparing: 'Cloud-GPU wird gestartet …',
    preparingSub: 'Beim ersten Start kann das einige Minuten dauern.',
    released: 'Die Cloud-GPU wurde wieder freigegeben – beim Start wird sie neu vorbereitet.',
  },
  // The waiting card (CloudWait.jsx). Its titles are panel.preparing /
  // panel.preparingSub (the GPU start) and status.loading / status.loadingSub
  // (the model load); these are the lines under them. No percentage anywhere:
  // nobody knows how far a GPU start has come.
  waiting: {
    gpuWhat: 'Ein Rechner in einem EU-Rechenzentrum wird für dein Modell eingeschaltet.',
    gpuNormal: 'Das ist normal. Bleib auf dieser Seite – wenn du sie verlässt, wird der Start abgebrochen.',
    gpuLong: 'Gerade dauert es länger als sonst. Das liegt an der Cloud, nicht an dir.',
    retry: 'Noch nicht geklappt – die Seite versucht es von selbst noch einmal (Versuch {n} von {total}).',
    modelWhat: 'Das dauert meist nur einige Sekunden.',
    modelNormal: 'Sobald das Modell bereit ist, bewegt sich der Arm von selbst.',
    modelLong: 'Gerade dauert es länger als sonst. Klappt es nicht, beendet der Roboter den Lauf von selbst und sagt dir, warum.',
    elapsed: 'Wartezeit',
  },
  // In the words of the native app's robot (edubotics_robot/texts_de.py), which refuses the same start.
  leader: {
    hint: 'Der Leader-Arm führt gerade. Bitte schalte ihn zuerst ab („Leader abschalten“).',
  },
  // D58: the reserved model and the robot name different scene cameras. A
  // warning only; Start stays possible. {then}/{now} come from sceneCameraNames
  // (the robot's own words, record_texts_de.SCENE_CAMERA_NAMES_DE).
  sceneMismatch:
    'Dieses Modell wurde mit Aufnahmen {then} trainiert, dein Roboter filmt jetzt mit {now}. Es kann deshalb '
    + 'schlechter greifen. Am besten nimmst du neue Episoden auf und trainierst neu.',
  sceneCameraNames: { legacy: 'der bisherigen Szenen-Kamera', tower_v1: 'der Turm-Kamera' },
  // C5-07: the robot's own two sentences (cloud_texts_de.MODEL_ROBOT_DE), said before anything is started.
  modelRobot: {
    other_robot: 'Dieses Modell wurde mit einem anderen Roboter trainiert und läuft auf diesem Roboter nicht. Wähle ein Modell, das mit Aufnahmen von diesem Roboter trainiert wurde.',
    unknown_robot: 'Für dieses Modell ist nicht bekannt, mit welchem Roboter es trainiert wurde. Auf diesem Roboter startet es deshalb nicht. Trainiere ein neues Modell mit Aufnahmen von diesem Roboter.',
  },
  // C5-07: a robot nobody activated, in the words of the native app's robot (edubotics_robot/texts_de.py).
  press: {
    notActivated: 'Der Roboter ist nicht aktiviert. Bitte drücke zuerst auf der Startseite „Roboter aktivieren“.',
    activating: 'Der Roboter wird gerade aktiviert. Bitte starte noch einmal, sobald er aktiv ist.',
  },
  // C5-07: a source that sends nothing, in the robot's words (cloud_texts_de.source_silent_de).
  silent: {
    camera: 'Die {name} sendet keine Bilder. Prüfe das Kabel der Kamera und starte dann noch einmal.',
    follower: 'Der Follower-Arm sendet keine Daten. Prüfe Kabel und Stromversorgung des Follower-Arms und starte dann noch einmal.',
  },
  // C5-07: what the robot waits for while a run is loading.
  waitsFor: {
    title: 'Der Roboter wartet …',
    camera: 'Von der {name} kommen noch keine Bilder. Prüfe das Kabel, wenn das so bleibt.',
    follower: 'Vom Follower-Arm kommen noch keine Daten. Prüfe Kabel und Stromversorgung, wenn das so bleibt.',
  },
  models: {
    title: 'Deine Modelle',
    loading: 'Modelle werden geladen …',
    empty: 'Noch kein fertig trainiertes Modell. Trainiere zuerst im Tab „Training“.',
    notAct: 'Noch nicht in der Cloud verfügbar (nur ACT-Modelle).',
    other_robot: 'Mit einem anderen Roboter trainiert – läuft auf diesem nicht.',
    unknown_robot: 'Nicht bekannt, mit welchem Roboter es trainiert wurde – läuft auf diesem nicht.',
    gpuStarting: 'Cloud-GPU wird gestartet … bitte kurz warten.',
    group: 'Gruppe',
  },
  summary: {
    cameras: 'Kameras im Modell: {list}',
    camerasMissing: 'Dieses Modell erwartet die Kamera(s) {missing} – am Roboter fehlen sie.',
    fps: 'Trainiert mit {fps} Bildern pro Sekunde',
  },
  usage: {
    line: 'Heute noch {min} Min. Cloud-Zeit (höchstens {session} Min. pro Lauf)',
    unknown: 'Cloud-Zeit heute: –',
  },
  status: {
    loading: 'Verbindung zur Cloud-GPU wird aufgebaut …',
    loadingSub: 'Das Modell wird geladen.',
    running: 'Läuft in der Cloud',
    holding: 'Arm hält an – warte auf die Cloud ({s} s)',
    rtt: 'Antwortzeit {ms} ms',
    planAge: 'Plan-Alter {ms} ms',
    gpu: 'GPU {ms} ms',
    endsIn: 'Endet in {mmss}',
    staleCamera: 'Kamera „{name}“ liefert seit über 5 Sekunden dasselbe Bild.',
  },
  errors: {
    robotOld: 'Roboter-Software aktualisieren, um die Cloud-Inferenz zu nutzen.',
    robotFailed: 'Der Roboter hat den Start abgelehnt.',
    robotUnreachable: 'Der Roboter antwortet nicht. Ist die Umgebung gestartet?',
    apiUnavailable: 'Die Cloud-Inferenz ist gerade nicht erreichbar. Bitte versuche es gleich noch einmal.',
    // Verification round C (VC-06): on a remote robot both session tokens go
    // encrypted for the key the robot's agent serves; without it nothing is sent.
    robotKeyUnreachable:
      'Der Roboter antwortet gerade nicht auf die Frage nach seinem Schlüssel, deshalb wird die '
      + 'Cloud-Sitzung nicht übertragen. Bitte die Verbindung zum Roboter prüfen und erneut starten.',
    robotKeyMissing:
      'Der Roboter hat seinen Schlüssel noch nicht bereitgestellt, deshalb wird die Cloud-Sitzung '
      + 'nicht übertragen. Bitte in ein paar Sekunden erneut starten; hilft das nicht, die Umgebung '
      + 'im System-Fenster neu starten.',
    encryptFailed:
      'Die Cloud-Sitzung konnte in diesem Browser nicht verschlüsselt werden. Bitte einen aktuellen '
      + 'Browser verwenden.',
    sealUnavailable:
      'Die Verschlüsselung für die Cloud-Sitzung konnte nicht geladen werden. Bitte die Seite neu laden.',
  },
};

/**
 * Fill `{name}` placeholders. A value that is missing stays visible as its
 * placeholder rather than turning into „undefined".
 *
 * @param {string} template
 * @param {object} values
 * @returns {string}
 */
export function fill(template, values = {}) {
  return String(template).replace(/\{(\w+)\}/g, (whole, key) => (
    Object.prototype.hasOwnProperty.call(values, key) && values[key] !== undefined && values[key] !== null
      ? String(values[key])
      : whole
  ));
}

export default cloudCopy;
