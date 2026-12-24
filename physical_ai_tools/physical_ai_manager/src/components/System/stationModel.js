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

export const STATION_DE = Object.freeze({
  silent: 'EduBotics antwortet gerade nicht. Die Seite versucht es von selbst weiter.',
  unreachable: 'EduBotics antwortet gerade nicht. Bitte kurz warten und noch einmal versuchen.',
  looking: 'Die Arme werden gesucht …',
  followerFirst: 'Bitte zuerst den Follower-Arm verbinden (oder Cloud-Modus wählen).',
  withoutLeader:
    'Ohne Leader-Arm funktionieren Programme, Steuern und Cloud-Inferenz. Zum Aufnehmen brauchst du einen Leader-Arm.',
  capture: 'Die Kameras sind gerade nicht verfügbar.',
  noPreview: 'Von dieser Kamera kommt gerade kein Vorschaubild.',
  sandbox: 'Eigene Python- und Java-Programme sind auf diesem PC gerade nicht verfügbar.',
  managed: 'Neue Versionen installiert die IT deiner Schule.',
  unmanaged: 'Diese Version aktualisiert sich nicht von selbst. Neue Versionen bekommt dieser PC von deiner Lehrkraft oder der IT.',
});

const objectOf = (value) => (value && typeof value === 'object' && !Array.isArray(value) ? value : {});
const textOf = (value) => (typeof value === 'string' ? value : '');

function armOf(arm, label) {
  const { code, message } = objectOf(arm);
  return { found: code === 'ok' || textOf(label) !== '', label: textOf(label), code: textOf(code), message: textOf(message) };
}

/** A part that works or says why not: '' while it works or says nothing. */
function problemOf(part, neutral) {
  const { ok, message } = objectOf(part);
  return ok === false ? textOf(message) || neutral : '';
}

/** Whose arm check the kit uses, or since when it does without one (owner R17, OQ-C4). */
function kitLineOf(check) {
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

function untrustedLineOf(count) {
  if (!Number.isInteger(count) || count < 1) return '';
  return `${count} Kalibrier-Ordner auf diesem PC ${count === 1 ? 'wird' : 'werden'} nicht verwendet. Bitte die IT ansprechen.`;
}

/**
 * @param {?object} status the station's /status, null before its first answer
 * @param {{starting: boolean, stopping: boolean}} asked what this page has asked for and has no answer to yet: the
 *   status it shows may be from before the click
 */
export function readStation(status, { starting = false, stopping = false } = {}) {
  const said = objectOf(status);
  const arm = objectOf(said.arm);
  const ports = objectOf(said.arms_identified);
  const kit = objectOf(said.kit);
  const follower = armOf(arm.follower, ports.follower);
  const leader = armOf(arm.leader, ports.leader);
  // A kit without a leader is whole: that is said in the page's words, never as a fault (owner R6).
  if (leader.code === 'leader_absent') leader.message = '';

  let phase = Object.hasOwn(ENVIRONMENT_DE, textOf(said.environment)) ? said.environment : null;
  if (stopping) phase = 'stopping';
  else if (starting && (phase === null || AT_REST.includes(phase))) phase = 'preparing';
  const environment = ENVIRONMENT_DE[phase ?? (said.robot_tier_up ? 'up' : 'down')];
  // Something of the environment runs, or is on its way in or out.
  const active = !!said.robot_tier_up || (phase !== null && !AT_REST.includes(phase));

  // Why no start goes on, where it is not an arm to be connected: the arm is fine, or another account has the robot.
  const other = follower.code === 'ok' || textOf(kit.holder) !== '' ? follower.message : '';
  return {
    follower,
    leader,
    looking: phase === 'looking',
    environment,
    starting: ON_ITS_WAY.includes(phase),
    up: phase === 'up' || (phase === null && !!said.robot_tier_up),
    active,
    canStop: active || arm.torqued !== false,
    startNeeds: other || STATION_DE.followerFirst,
    proxyNotes: Array.isArray(said.proxy_notes) ? said.proxy_notes.filter((line) => textOf(line) !== '') : [],
    captureLine: problemOf(said.capture, STATION_DE.capture),
    sandboxLine: problemOf(said.sandbox, STATION_DE.sandbox),
    kitLine: kitLineOf(kit.arm_check),
    untrustedLine: untrustedLineOf(kit.untrusted_folders),
    version: textOf(said.agent_version),
    updateLine: said.update_mode === 'managed' ? STATION_DE.managed : STATION_DE.unmanaged,
  };
}

/** What is known about the two arms, in the pill's words (owner R6: a leader is never needed). */
export function armsWordsDe({ follower, leader }) {
  if (!follower.found) return 'Nicht erkannt';
  return leader.found ? 'Beide Arme erkannt' : 'Follower erkannt, kein Leader';
}
