// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.
//
// What the System tab says about the native app's station (spec C, C4-08b, RC-6):
// `readStation` turns its /status (native/engine/edubotics_station/system_api.py)
// into what the page draws. Every part can be there, be missing (an older
// station) or hold what nobody knows yet, and this tab is where a student would
// repair it: nothing here throws, a value that is none is left out, and an
// unknown code gets the station's own sentence or a neutral one. The station's
// sentences are shown as they are.

/** The phases of supervisor.py: the word on the screen bar and, while something is under way, what it is. */
export const ENVIRONMENT_DE = Object.freeze({
  down: { word: 'gestoppt' },
  looking: { word: 'gestoppt' },
  preparing: {
    word: 'startet',
    line: 'Der Start wird vorbereitet. Im Schulnetz kann das bis zu einer Minute dauern. Bitte warten.',
  },
  starting: { word: 'startet', line: 'Arm und Kameras werden gestartet. Das kann bis zu zwei Minuten dauern. Bitte warten.' },
  up: { word: 'läuft' },
  stopping: { word: 'stoppt', line: 'Die Umgebung wird beendet. Eine laufende Aufnahme wird vorher noch gespeichert.' },
  ending: { word: 'stoppt', line: 'Die Umgebung wird beendet.' },
  waiting: { word: 'startet neu', line: 'Die Umgebung hat sich unerwartet beendet und startet gleich von selbst neu.' },
  leaving: { word: 'gestoppt', line: 'EduBotics wird gerade beendet.' },
  gone: { word: 'gestoppt', line: 'EduBotics wird gerade beendet.' },
});
const AT_REST = ['down', 'looking'];
const ON_ITS_WAY = ['preparing', 'starting', 'waiting'];
// What the page does not know: the station has not answered yet, or does not any more.
const ASKED = { word: '…', line: 'EduBotics wird gefragt …' };
const SILENT = { word: 'keine Antwort', line: 'Ob die Roboter-Umgebung noch läuft, ist gerade nicht bekannt.' };

export const STATION_DE = Object.freeze({
  silent: 'EduBotics antwortet nicht. Bitte kurz warten. Bleibt das so, EduBotics schließen und neu öffnen.',
  unreachable: 'EduBotics antwortet gerade nicht. Bitte kurz warten und noch einmal versuchen.',
  looking: 'Die Arme werden gesucht …',
  followerFirst: 'Bitte zuerst den Follower-Arm verbinden (oder Cloud-Modus wählen).',
  withoutLeader:
    'Ohne Leader-Arm funktionieren Programme, Steuern und Cloud-Inferenz. Zum Aufnehmen brauchst du einen Leader-Arm.',
  // To whoever plugs one in: 12 V destroys its servos, and a V1's older 12 V supply has the same plug. It stands beside a V1
  // without a leader as well.
  leaderSupply:
    'Wenn du einen Leader-Arm anschließt: Er hat ein eigenes 6-V-Netzteil (runder Stecker). Das 12-V-Netzteil des '
    + 'Follower-Arms nie an ihn anschließen, auch wenn der Stecker passt: Es kann seine Motoren zerstören.',
  // A leader needs no calibration by a student: one look, in the pose its holder has (C5-02).
  leaderCheck: 'Lege den Leader-Arm in seine Halterung und drücke dann „Leader prüfen“.',
  leaderCheckButton: 'Leader prüfen',
  leaderChecking: 'Wird geprüft …',
  leaderCheckNeeds: 'Dafür muss die Umgebung laufen.',
  swappedFirst: 'Bitte zuerst Leader- und Follower-Arm richtig anschließen.',
  // At rest the arms are looked at only when somebody asks: arms that are right by now would be called swapped still.
  swappedAgain: 'Danach „Arme verbinden“ klicken: Bis dahin bleibt dieser Hinweis stehen.',
  capture: 'Die Kameras sind gerade nicht verfügbar.',
  noPreview: 'Von dieser Kamera kommt gerade kein Vorschaubild.',
  sandbox: 'Eigene Python- und Java-Programme sind auf diesem PC gerade nicht verfügbar.',
  managed: 'Neue Versionen installiert die IT deiner Schule.',
  earlierTitle: 'Frühere EduBotics-Version',
  earlierRead: 'Verstanden',
  unmanaged: 'Diese Version aktualisiert sich nicht von selbst. Neue Versionen bekommt dieser PC von deiner Lehrkraft oder der IT.',
});

const objectOf = (value) => (value && typeof value === 'object' && !Array.isArray(value) ? value : {});
const textOf = (value) => (typeof value === 'string' ? value : '');

// The arm link's codes for „there is none", and those a cable or the power supply can be behind.
const NOT_THERE = ['', 'not_asked', 'not_built', 'no_board', 'leader_absent'];
// The arms hang on each other's board: one sentence, and what it asks for comes before everything else.
const SWAPPED = ['leader_on_follower_bus', 'leader_ids_present', 'follower_on_leader_port'];
const CABLES = ['no_board', 'board_bus_silent', 'port_silent', 'all_silent', 'arm_spec_missing'];

/** One arm. `usable` is the one word for „it works", and the only one a sentence may be built on: an arm can be plugged in,
 *  have a port, and be the wrong one, not set up or newer than this app. `absent`: there is none, which is no fault of one.
 *  `connected`: the arm link has it, whatever it says of its servos. */
function armOf(arm, label) {
  const { code: given, message, state } = objectOf(arm);
  const code = textOf(given);
  return {
    usable: code === 'ok', connected: state === 'ok', absent: NOT_THERE.includes(code), label: textOf(label), code, message: textOf(message),
  };
}

/** How something ended, and how long ago: it is read later than it was said. */
function endOf(noted) {
  const { message, age_s: age } = objectOf(noted);
  if (textOf(message) === '') return null;
  const minutes = Number.isFinite(age) ? Math.floor(age / 60) : 0;
  const [count, one, more] = minutes < 60 ? [minutes, 'einer Minute', 'Minuten'] : [Math.floor(minutes / 60), 'einer Stunde', 'Stunden'];
  return { ago: count < 1 ? '' : `Vor ${count === 1 ? one : `${count} ${more}`}: `, message };
}

/** Whether `/status` itself says `text`: then no page keeps it, or it would outlive what it is about. */
export function isSaidByStation(status, text) {
  const said = objectOf(status);
  return [objectOf(said.arm).warning, objectOf(said.last_end).message, objectOf(said.last_reset).message, said.scene_camera_hint]
    .includes(text);
}

/** A part that works or says why not: '' while it works or says nothing. */
function problemOf(part, neutral) {
  const { ok, message } = objectOf(part);
  return ok === false ? textOf(message) || neutral : '';
}

/** Whose arm check the kit uses, or since when it does without one (owner R17, OQ-C4). Where the station has a sentence of its
 *  own (edubotics_station/texts_de.py's CALIBRATION_DE: an older one, one of another arm, none and what helps), that is the
 *  line; beside this account's own, of which such a sentence says no name, it is the second one. */
function kitLineOf(check) {
  const { present, code, message } = objectOf(check);
  const [own, told] = [ownLineOf(check), textOf(message)];
  if (told === '') return own;
  const skipped = own?.skipped === true;
  return present === true && code === 'own' && own ? { ...own, more: told } : { skipped: skipped || present !== true, text: told };
}

function ownLineOf(check) {
  const { present, kind, created_utc: created, account, own } = objectOf(check);
  if (present !== true) return null;
  const at = new Date(textOf(created));
  const date = Number.isNaN(at.getTime()) ? ''
    : at.toLocaleDateString('de-DE', { day: '2-digit', month: '2-digit', year: 'numeric' });
  const by = textOf(account) || 'einem unbekannten Konto';
  if (kind === 'camera_only') {
    const since = date && ` seit ${date}`;
    return {
      skipped: true,
      text: `Ohne Arm-Check${since}: nur die Kamera ist eingemessen${own === true ? ' (dein Konto)' : `, übersprungen von ${by}`}.`,
    };
  }
  const from = date && ` vom ${date}`;
  if (kind !== 'arm_check') return { skipped: false, text: `Für diesen Roboter ist eine Kalibrierung${from} gespeichert.` };
  return { skipped: false, text: `Arm-Check${from}${own === true ? ' (dein Konto)' : `, erstellt von ${by}`}` };
}

/** What the station tells of the product before this one, until this PC's account has read it: '' then, and on the page of
 *  another device, which is not that account (C7-05). */
function earlierOf({ zone, legacy_product: product }) {
  const { acknowledged, message } = objectOf(product);
  return zone === 'local' && acknowledged !== true ? textOf(message) : '';
}

function untrustedLineOf(count) {
  if (!Number.isInteger(count) || count < 1) return '';
  return `${count} Kalibrier-Ordner auf diesem PC ${count === 1 ? 'wird' : 'werden'} nicht verwendet. Bitte die IT ansprechen.`;
}

/**
 * @param {?object} status the station's /status, null before its first answer
 * @param {{starting: boolean, stopping: boolean, silent: boolean}} here what only this page knows: what it has asked for
 *   and has no answer to yet (the status it shows may be from before the click), and that the station does not answer
 */
export function readStation(status, { starting = false, stopping = false, silent = false } = {}) {
  const said = objectOf(status);
  const arm = objectOf(said.arm);
  const ports = objectOf(said.arms_identified);
  const kit = objectOf(said.kit);
  const follower = armOf(arm.follower, ports.follower);
  const leader = armOf(arm.leader, ports.leader);
  // A kit without a leader is whole: that is said in the page's words, never as a fault (owner R6).
  if (leader.code === 'leader_absent') leader.message = '';

  const swapped = [follower, leader].find((one) => SWAPPED.includes(one.code))?.message ?? '';
  if (swapped) [follower, leader].filter((one) => SWAPPED.includes(one.code)).forEach((one) => { one.message = ''; });

  let phase = Object.hasOwn(ENVIRONMENT_DE, textOf(said.environment)) ? said.environment : null;
  if (stopping) phase = 'stopping';
  else if (starting && (phase === null || AT_REST.includes(phase))) phase = 'preparing';
  const environment = silent ? SILENT : status ? ENVIRONMENT_DE[phase ?? (said.robot_tier_up ? 'up' : 'down')] : ASKED;
  const up = !silent && (phase === 'up' || (phase === null && !!said.robot_tier_up));
  // Something of the environment runs, or is on its way in or out.
  const active = !!said.robot_tier_up || (phase !== null && !AT_REST.includes(phase));

  return {
    follower,
    leader,
    swapped,
    looking: phase === 'looking',
    environment,
    starting: !silent && ON_ITS_WAY.includes(phase),
    up,
    ended: starting ? null : endOf(said.last_end),
    // Whoever stopped a start asked for that end.
    endedAsAsked: objectOf(said.last_end).code === 'cancelled',
    reset: endOf(said.last_reset),
    resetFailed: objectOf(said.last_reset).ok !== true,
    active,
    canStop: active || arm.torqued !== false,
    armWarning: textOf(arm.warning),
    // „Connect it first" is for an arm that is not there; one that is there and not usable, or in another account's hands,
    // has a sentence of its own.
    startNeeds: (swapped && STATION_DE.swappedFirst) || ((textOf(kit.holder) || !follower.absent) && follower.message) || STATION_DE.followerFirst,
    cablesHelp: CABLES.includes(follower.code),
    proxyNotes: Array.isArray(said.proxy_notes) ? said.proxy_notes.filter((line) => textOf(line) !== '') : [],
    // Also beside a camera that works: too little light, another socket.
    captureLine: textOf(objectOf(said.capture).message) || problemOf(said.capture, STATION_DE.capture),
    // The students' programs come and go with the environment: without a word of the station's that is no fault.
    sandboxLine: problemOf(said.sandbox, up && objectOf(said.container_status).code_runner !== 'running' ? STATION_DE.sandbox : ''),
    kitLine: kitLineOf(kit.arm_check),
    untrustedLine: untrustedLineOf(kit.untrusted_folders),
    version: textOf(said.agent_version),
    earlier: earlierOf(said),
    updateLine: said.update_mode === 'managed' ? STATION_DE.managed : STATION_DE.unmanaged,
  };
}

/** What is known about the two arms, in the pill's words (owner R6: a leader is never needed). */
export function armsWordsDe({ follower, leader }) {
  if (!follower.usable) return follower.absent ? 'Nicht erkannt' : 'Nicht bereit';
  if (leader.usable) return 'Beide Arme erkannt';
  return leader.absent ? 'Follower erkannt, kein Leader' : 'Follower erkannt, Leader nicht bereit';
}
