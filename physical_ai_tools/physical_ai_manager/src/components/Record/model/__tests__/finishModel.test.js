// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.

// The finish card (spec §3.11 table) and „Diese Sitzung" (§3.10).

import {
  EMPTY_FINISH, EMPTY_RECORD_SESSION, COLLISION_END_NOTE_DE, ERROR_STOP_INCOMPLETE_DE, ERROR_STOP_SAVED_DE,
} from '../../../../features/tasks/recordSession';
import RECORD_COPY from '../recordCopy';
import {
  POINTS_TO_DATEN_TAB, UPLOAD_START_GRACE_MS, datasetIdOf, finishSteps, sessionView,
} from '../finishModel';

const NOW = 1_700_000_000_000;
const F = RECORD_COPY.finish;
const SNAP = {
  taskName: 'Würfel', userId: 'schule-A', robotType: 'omx_f', pushToHub: true, privateMode: true,
  numEpisodes: 3, episodeTime: 20, warmupTime: 5, resetTime: 5, fps: 30,
};
const REPO = 'schule-A/omx_f_Wuerfel';

const session = (finish, patch = {}) => ({
  ...EMPTY_RECORD_SESSION, id: 1, savedCount: 2, snapshot: SNAP, startedHere: true,
  finish: { ...EMPTY_FINISH, endedAt: NOW - 1000, ...finish }, ...patch,
});
const states = (card) => card.steps.map((s) => `${s.key}:${s.state}`);
const actionIds = (card) => card.actions.map((a) => a.id);

describe('finishSteps', () => {
  it('hidden for idle, nothing and a dismissed finish', () => {
    expect(finishSteps(session({ state: 'idle' })).visible).toBe(false);
    expect(finishSteps(session({ state: 'nothing' })).visible).toBe(false);
    expect(finishSteps(session({ state: 'uploading', dismissed: true })).visible).toBe(false);
    expect(finishSteps(null).visible).toBe(false);
  });

  it('finalizing: step 1 now, no buttons', () => {
    const c = finishSteps(session({ state: 'finalizing' }), { nowWallMs: NOW });
    expect(states(c)).toEqual(['finalize:now', 'upload:', 'register:']);
    expect(c.title).toBe('2 Episoden werden gespeichert');
    expect(c.steps[1].label).toBe('Zu Hugging Face hochladen (privat)');
    expect(c.actions).toEqual([]);
  });

  it('uploading: step 2 now with the percentage and the bar', () => {
    const c = finishSteps(session({ state: 'uploading', expectedRepoId: REPO, repoId: REPO, uploadPct: 42 }), { nowWallMs: NOW });
    expect(states(c)).toEqual(['finalize:done', 'upload:now', 'register:']);
    expect(c.steps[1].pct).toBe('42 %');
    expect(c.barPct).toBe(42);
    expect(c.hint).toBe('Das Hochladen läuft im Hintergrund weiter.');
    expect(actionIds(c)).toEqual(['newRecording']);
  });

  it('uploading with the link lost: the state is unknown', () => {
    const c = finishSteps(session({ state: 'uploading', linkLost: true }), { nowWallMs: NOW + 60000 });
    expect(states(c)).toEqual(['finalize:done', 'upload:unknown', 'register:']);
    expect(c.steps[1].detail).toBe(F.unknown);
    expect(c.barPct).toBeNull();
  });

  it('no status 15 s after the end while connected: it never began', () => {
    const s = session({ state: 'uploading', expectedRepoId: REPO, endedAt: NOW });
    expect(states(finishSteps(s, { nowWallMs: NOW + UPLOAD_START_GRACE_MS - 1 }))).toEqual(['finalize:done', 'upload:now', 'register:']);
    const c = finishSteps(s, { nowWallMs: NOW + UPLOAD_START_GRACE_MS });
    expect(states(c)).toEqual(['finalize:done', 'upload:failed', 'register:skipped']);
    expect(c.steps[1].detail).toBe('Das Hochladen hat nicht begonnen.');
    expect(actionIds(c)).toEqual(['newRecording']);
    // not while the link is down — then nothing is known
    expect(states(finishSteps(s, { nowWallMs: NOW + 60000, heartbeat: 'timeout' }))[1]).toBe('upload:now');
    // and not once a status arrived
    const started = session({ state: 'uploading', expectedRepoId: REPO, repoId: REPO, uploadPct: 1, endedAt: NOW });
    expect(states(finishSteps(started, { nowWallMs: NOW + 60000 }))[1]).toBe('upload:now');
  });

  it('registering: step 3 now', () => {
    expect(states(finishSteps(session({ state: 'registering', repoId: REPO }))))
      .toEqual(['finalize:done', 'upload:done', 'register:now']);
  });

  it('done: all done, the saved name, „Weiter zum Training"', () => {
    const c = finishSteps(session({ state: 'done', repoId: REPO, registerState: 'done' }));
    expect(states(c)).toEqual(['finalize:done', 'upload:done', 'register:done']);
    expect(c.title).toBe('Dein Datensatz ist bereit');
    expect(c.savedAs).toEqual({ label: 'Privat gespeichert als', repoId: REPO });
    expect(c.hint).toBe('');
    expect(actionIds(c)).toEqual(['toTraining', 'newRecording']);
    expect(c.actions[0]).toMatchObject({ label: 'Weiter zum Training', variant: 'primary' });
  });

  it('done but not registered: step 3 says so, with the hint (V2-5)', () => {
    const c = finishSteps(session({ state: 'done', repoId: REPO, registerState: 'skipped' }));
    expect(c.hint).toBe(F.registerHint);
    expect(states(c)).toEqual(['finalize:done', 'upload:done', 'register:skipped']);
    const failed = finishSteps(session({ state: 'done', repoId: REPO, registerState: 'failed' }));
    expect(states(failed)).toEqual(['finalize:done', 'upload:done', 'register:failed']);
    expect(failed.hint).toBe(F.registerHint);
    const pub = finishSteps(session({ state: 'done', repoId: REPO }, { snapshot: { ...SNAP, privateMode: false } }));
    expect(pub.savedAs.label).toBe('Öffentlich gespeichert als');
    expect(pub.steps[1].label).toBe('Zu Hugging Face hochladen (öffentlich)');
  });

  it.each([
    // the choice, what the recorder made of it, what the repository is → the label, and why it is not as chosen
    ['public all the way', false, false, false, 'Öffentlich gespeichert als', false],
    ['earlier lessons were private', false, true, true, 'Privat gespeichert als', true],
    ['earlier lessons were private, an old robot does not say more', false, true, null, 'Privat gespeichert als', true],
    ['the repository was private all along', false, false, true, 'Privat gespeichert als', false],
    ['set to public on the website meanwhile', false, true, false, 'Öffentlich gespeichert als', false],
    ['private all the way', true, true, true, 'Privat gespeichert als', false],
    ['an old robot tells nothing', true, null, null, 'Privat gespeichert als', false],
  ])('the card says what happened: %s', (_name, chosen, wire, repository, label, why) => {
    const card = (state) => finishSteps(session({ state, repoId: REPO, isPrivate: repository, endedAt: NOW - 1000 },
      { snapshot: { ...SNAP, privateMode: chosen }, privateMode: wire }), { nowWallMs: NOW });
    expect(card('done').savedAs.label).toBe(label);
    for (const c of ['uploading', 'registering', 'done'].map(card)) {
      expect(c.steps[1].label).toBe(`Zu Hugging Face hochladen (${label.startsWith('Privat') ? 'privat' : 'öffentlich'})`);
      expect(c.note).toBe(why ? 'Der Datensatz bleibt privat, obwohl du „Öffentlich“ gewählt hast, weil frühere Episoden '
        + 'darin privat aufgenommen wurden.' : '');
    }
  });

  it('why it stays private comes after what ended the session, and not on a card that uploads nothing', () => {
    const kept = { snapshot: { ...SNAP, privateMode: false }, privateMode: true };
    expect(finishSteps(session({ state: 'done', repoId: REPO, endNote: COLLISION_END_NOTE_DE }, kept)).note)
      .toBe(`${COLLISION_END_NOTE_DE} ${F.staysPrivate}`);
    expect(finishSteps(session({ state: 'local_done' }, kept)).note).toBe('');
    expect(finishSteps(session({ state: 'done', repoId: REPO }, { ...kept, startedHere: false })).note).toBe('');
  });

  it('held back from a public repository: the sentence alone, it says what to do in Daten', () => {
    const held = 'Nicht hochgeladen: Der Datensatz „Würfel“ ist auf Hugging Face öffentlich, und eine private Aufnahme liegt nur '
      + 'hier: Episode 2. Lege sie im Tab Daten mit „Aufteilen“ in einen eigenen Datensatz. Oder wähle im Tab Daten beim '
      + 'Hochladen „Auch die privaten Aufnahmen veröffentlichen“.';
    const c = finishSteps(session({ state: 'upload_failed', repoId: REPO, message: held }));
    expect(c.steps[1].detail).toBe(held);
    expect(c.savedAs).toEqual({ label: 'Auf diesem Rechner gespeichert als', repoId: REPO });
  });

  it('upload_failed: the server text and where to upload later', () => {
    const c = finishSteps(session({ state: 'upload_failed', message: 'Dieser Namensraum gehört nicht zu deinem Konto.' }));
    // round 7: step 3 will not happen, so it is skipped, never „still to come"
    expect(states(c)).toEqual(['finalize:done', 'upload:failed', 'register:skipped']);
    expect(c.steps[1].detail)
      .toBe('Dieser Namensraum gehört nicht zu deinem Konto. Du kannst den Datensatz später im Tab Daten hochladen.');
    expect(c.title).toBe('Hochladen fehlgeschlagen');
    expect(c.savedAs).toEqual({ label: 'Auf diesem Rechner gespeichert als', repoId: REPO });
    expect(actionIds(c)).toEqual(['newRecording']);
  });

  it('local_done: upload and list skipped', () => {
    const c = finishSteps(session({ state: 'local_done' }, { snapshot: { ...SNAP, pushToHub: false } }));
    expect(states(c)).toEqual(['finalize:done', 'upload:skipped', 'register:skipped']);
    expect(c.steps[1].detail).toBe('Nicht hochgeladen (Hochladen ist ausgeschaltet)');
    expect(c.savedAs.repoId).toBe(REPO);
  });

  it('stopped_error with nothing saved: the reason, nothing claimed failed or done', () => {
    const c = finishSteps(session({ state: 'stopped_error' }, { savedCount: 0, errorText: 'Die Kameras senden keine Bilder.' }));
    expect(states(c)).toEqual(['finalize:skipped', 'upload:skipped', 'register:skipped']);
    expect(c.note).toBe('Die Kameras senden keine Bilder.');
    expect(c.title).toBe('Die Aufnahme wurde gestoppt');
    expect(actionIds(c)).toEqual(['newRecording']);
  });

  it('F3: stopped_error whose saved episodes are safe: finalize ✓, upload skipped with where to do it', () => {
    const why = 'Aufnahme gestoppt: Frame konnte nicht gespeichert werden.';
    const c = finishSteps(session({ state: 'stopped_error' }, { errorText: `${why} ${ERROR_STOP_SAVED_DE}` }));
    expect(states(c)).toEqual(['finalize:done', 'upload:skipped', 'register:skipped']);
    expect(c.note).toBe(why);
    expect(c.steps[1].detail).toBe(ERROR_STOP_SAVED_DE);
    expect(c.steps.some((x) => x.state === 'failed')).toBe(false);
    expect(c.savedAs).toEqual({ label: 'Auf diesem Rechner gespeichert als', repoId: REPO });
  });

  it('F3: stopped_error whose finalize failed: a clear incomplete dataset', () => {
    const why = 'Aufnahme gestoppt: Frame konnte nicht gespeichert werden.';
    const c = finishSteps(session({ state: 'stopped_error' }, { errorText: `${why} ${ERROR_STOP_INCOMPLETE_DE}` }));
    expect(states(c)).toEqual(['finalize:failed', 'upload:skipped', 'register:skipped']);
    expect(c.title).toBe('Datensatz nicht abgeschlossen');
    expect(c.steps[0].detail).toBe(ERROR_STOP_INCOMPLETE_DE);
    expect(c.note).toBe(why);
    expect(c.savedAs).toBeNull();
  });

  it('stopped_error from an older robot with saved episodes: the dataset state is unknown, not failed', () => {
    const c = finishSteps(session({ state: 'stopped_error' }, { errorText: 'Die Kameras senden keine Bilder.' }));
    expect(states(c)).toEqual(['finalize:unknown', 'upload:skipped', 'register:skipped']);
    expect(c.note).toBe('Die Kameras senden keine Bilder.');
  });

  it('upload_failed whose sentence already says where to upload later: said once', () => {
    const stall = 'Das Hochladen kommt nicht mehr voran. Prüfe die Internetverbindung des Roboters. Der Datensatz '
      + 'bleibt auf dem Roboter gespeichert; du kannst ihn später im Tab Daten hochladen.';
    const c = finishSteps(session({ state: 'upload_failed', message: stall }));
    expect(c.steps[1].detail).toBe(stall);
  });

  // G-9 (Daten 2.0): every failure sentence that already sends the student to
  // the Daten tab is said once — no second „später im Tab Daten hochladen".
  // The robot's sentences (record_texts_de, spec §J.6 [R]) verbatim.
  it.each([
    // R2-1: true with AND without a sync record — it promises nothing about what
    // „Beide behalten" keeps and points to the Daten tab, whose per-dataset tip
    // says it (keepBoth.tip / keepBoth.tipNoBase)
    ['HUB_CHANGED_SINCE_CHECK_DE', 'Auf Hugging Face hat sich der Datensatz inzwischen geändert. Es wurde nichts hochgeladen. Öffne den Tab Daten und entscheide, welche Version du behalten willst. Dort steht auch, was „Beide behalten“ bei diesem Datensatz behält.'],
    ['UPLOAD_HUB_DIFFERS_DE', 'Auf Hugging Face gibt es diesen Datensatz schon in einer anderen Version. Es wurde nichts überschrieben. Öffne den Tab Daten, vergleiche beide Versionen und entscheide dort.'],
    // T1-3: neither assumes an online version (the local gate refuses a copy that was never uploaded too)
    ['UPLOAD_IN_SESSION_DE', 'Nicht hochgeladen: Der Datensatz ist nicht vollständig gespeichert. Auf Hugging Face wurde nichts verändert. Wähle im Tab Daten „Reparieren“ oder lade dort die Online-Version, falls es eine gibt.'],
    ['UPLOAD_DAMAGED_DE', 'Nicht hochgeladen: Der Datensatz ist beschädigt. Auf Hugging Face wurde nichts verändert. Wähle im Tab Daten „Reparieren“: Alle heilen Episoden bleiben erhalten.'],
    ['UPLOAD_NOT_KNOWN_DE', 'Nicht hochgeladen: Der Datensatz lässt sich nicht öffnen, und der Grund ist nicht bekannt. Er ist unverändert. Wähle im Tab Daten „Reparieren“.'],
    ['UPLOAD_BROKEN_DE', 'Nicht hochgeladen: Der Datensatz auf dem Roboter ist unvollständig oder beschädigt. Auf Hugging Face wurde nichts verändert. Lade im Tab Daten die Online-Version, falls es eine gibt.'],
    ['UPLOAD_NOT_CHECKED_DE', 'Nicht hochgeladen: Der Datensatz konnte gerade nicht geprüft werden. Er ist unverändert. Versuche es gleich noch einmal. Hilft das nicht, prüfe im Tab Daten, ob noch genug Speicher frei ist, und starte die Umgebung neu.'],
    ['SYNC_CONFLICT_DE', 'Dieser Datensatz wurde hier geändert, und auf Hugging Face gibt es inzwischen eine neuere Version. Entscheide im Tab Daten, welche du behalten willst, und starte dann die Aufnahme neu.'],
    ['SYNC_UNKNOWN_DE', 'Der Datensatz hier und der auf Hugging Face sind verschieden, und EduBotics kann nicht erkennen, welcher neuer ist. Entscheide im Tab Daten, welche Version du behalten willst, und starte dann die Aufnahme neu.'],
    ['AUTO_UPLOAD_NO_WORKER_DE', 'Automatisches Hochladen fehlgeschlagen: Der Hugging-Face-Dienst des Roboters konnte nicht starten. Lade den Datensatz später im Tab Daten hoch.'],
    ['AUTO_UPLOAD_BUSY_DE', 'Automatisches Hochladen übersprungen: Gerade läuft ein anderer Hugging-Face-Vorgang. Wenn er beendet ist, lade den Datensatz im Tab Daten hoch.'],
    ['AUTO_UPLOAD_REFUSED_DE', 'Automatisches Hochladen fehlgeschlagen: Der Hugging-Face-Dienst des Roboters hat die Anfrage abgelehnt. Lade den Datensatz später im Tab Daten hoch.'],
    ['AUTO_UPLOAD_FAILED_DE', 'Automatisches Hochladen fehlgeschlagen. Lade den Datensatz später im Tab Daten hoch.'],
    ['sync_disk_de', 'Die neuere Version von Hugging Face braucht 2,1 GB, frei sind 1,4 GB, und für Aufnahmen müssen 3 GB frei bleiben. Die Aufnahme wurde nicht gestartet. Lösche zuerst alte Datensätze im Tab Daten.'],
  ])('upload_failed with %s: the sentence alone, no second „später hochladen"', (_name, sentence) => {
    expect(POINTS_TO_DATEN_TAB.test(sentence)).toBe(true);
    const c = finishSteps(session({ state: 'upload_failed', message: sentence }));
    expect(c.steps[1].detail).toBe(sentence);
    expect(c.steps[1].detail).not.toContain(F.later);
  });

  it('G-9: every sentence the old rule matched still matches', () => {
    expect(POINTS_TO_DATEN_TAB.test('… du kannst ihn später im Tab Daten hochladen.')).toBe(true);
    expect(POINTS_TO_DATEN_TAB.test('Lade den Datensatz später im Tab Daten hoch.')).toBe(true);
    expect(POINTS_TO_DATEN_TAB.test('Dieser Namensraum gehört nicht zu deinem Konto.')).toBe(false);
    expect(POINTS_TO_DATEN_TAB.test('Datentab')).toBe(false);
  });

  it('F4: local_done for a session that ran without upload names why, once (in the note)', () => {
    const off = 'Aufnahme ohne Hochladen: Auf dem Roboter ist kein Hugging-Face-Token gespeichert.';
    const c = finishSteps(session({ state: 'local_done', uploadOff: off, endNote: off }));
    expect(states(c)).toEqual(['finalize:done', 'upload:skipped', 'register:skipped']);
    expect(c.note).toBe(off);
    expect(c.steps[1].detail).toBe('Nicht hochgeladen (Hochladen war für diese Aufnahme aus)');
    expect(c.steps[1].label).toBe('Zu Hugging Face hochladen');
  });

  it('round 7: an upload that never began skips step 3 too', () => {
    const c = finishSteps(session({ state: 'uploading', endedAt: NOW - UPLOAD_START_GRACE_MS - 1 }), { nowWallMs: NOW });
    expect(states(c)).toEqual(['finalize:done', 'upload:failed', 'register:skipped']);
  });

  it('finalize_failed (V1-2): step 1 failed with the server text, nothing uploaded, nothing claimed ready', () => {
    const why = 'Datensatz konnte nicht abgeschlossen werden. Öffne den Tab Daten und wähle dort „Reparieren“.';
    const local = finishSteps(session({ state: 'finalize_failed', message: why }, { snapshot: { ...SNAP, pushToHub: false } }));
    expect(states(local)).toEqual(['finalize:failed', 'upload:skipped', 'register:skipped']);
    expect(local.steps[0].detail).toBe(why);
    expect(local.title).toBe('Datensatz nicht abgeschlossen');
    expect(local.title).not.toBe(F.titleDone);
    expect(local.savedAs).toBeNull();
    expect(actionIds(local)).toEqual(['newRecording']);
    // upload ON: the steps that will not happen are skipped, not „still to come"
    const hub = finishSteps(session({ state: 'finalize_failed', message: why }));
    expect(states(hub)).toEqual(['finalize:failed', 'upload:skipped', 'register:skipped']);
    expect(hub.steps[1].label).toBe('Zu Hugging Face hochladen (privat)');
    expect(hub.steps[1].detail).toBe('');
  });

  it('the title counts right (V2-4): one episode, several, none', () => {
    expect(finishSteps(session({ state: 'finalizing' }, { savedCount: 1 })).title).toBe('1 Episode wird gespeichert');
    expect(finishSteps(session({ state: 'finalizing' }, { savedCount: 3 })).title).toBe('3 Episoden werden gespeichert');
    expect(finishSteps(session({ state: 'finalizing' }, { savedCount: 0 })).title).toBe('Aufnahme wird abgeschlossen …');
  });

  it('after an end the link did not see, the upload is unknown — never „nicht begonnen" (V2-6)', () => {
    const c = finishSteps(session({ state: 'uploading', expectedRepoId: REPO, endedAt: NOW, linkLost: true }), {
      nowWallMs: NOW + 60000, heartbeat: 'connected',
    });
    expect(states(c)).toEqual(['finalize:done', 'upload:unknown', 'register:']);
    expect(c.steps[1].detail).not.toBe(F.notStarted);
  });

  it('the end note is one line under the title', () => {
    const c = finishSteps(session({ state: 'uploading', endNote: COLLISION_END_NOTE_DE }), { nowWallMs: NOW });
    expect(c.note).toBe('Die Aufnahme wurde nach der Kollision beendet.');
  });

  it('an adopted session (privacy unknown) names the step without a claim', () => {
    const c = finishSteps(session({ state: 'done', repoId: REPO }, { snapshot: { ...SNAP, privateMode: null } }));
    expect(c.steps[1].label).toBe('Zu Hugging Face hochladen');
    expect(c.savedAs.label).toBe('Gespeichert als');
  });
});

describe('datasetIdOf', () => {
  it('prefers the reported repo, then the expected one, then the local name', () => {
    expect(datasetIdOf(session({ repoId: 'x/y', expectedRepoId: REPO }))).toBe('x/y');
    expect(datasetIdOf(session({ expectedRepoId: REPO }))).toBe(REPO);
    expect(datasetIdOf(session({}))).toBe(REPO);
    expect(datasetIdOf(session({}, { snapshot: { ...SNAP, userId: '' } }))).toBe('omx_f_Wuerfel');
  });
});

describe('sessionView', () => {
  const at = new Date(2026, 8, 29, 10, 7).getTime();
  const s = {
    ...EMPTY_RECORD_SESSION,
    id: 4,
    savedCount: 3,
    adopted: true,
    adoptedSavedCount: 1,
    snapshot: SNAP,
    episodes: [
      { n: 2, outcome: 'saved', durationS: 20, wallMs: at, early: false },
      { n: 3, outcome: 'collision', durationS: 6.4, wallMs: at, early: false },
      { n: 3, outcome: 'saved', durationS: 12, wallMs: at, early: true },
    ],
  };

  it('rows newest first; saved rows numbered, discarded „–", each with a duration', () => {
    const v = sessionView(s, { nowWallMs: at + 60000 });
    expect(v.rows.map((r) => [r.num, r.title, r.sub, r.duration, r.discarded])).toEqual([
      ['3', 'Episode 3', 'Gespeichert (vorzeitig) · 10:07', '0:12', false],
      ['–', 'Kollision, verworfen', 'Episode 3 · 10:07', '0:06', true],
      ['2', 'Episode 2', 'Gespeichert · 10:07', '0:20', false],
    ]);
    expect(v.rows.every((r) => !r.isNew)).toBe(true);
  });

  it('the chip, the adopted note and the sum line', () => {
    const v = sessionView(s, { nowWallMs: at });
    expect(v.chip).toEqual({ text: '2 gespeichert', ok: true });
    expect(v.note).toBe('1 Episode wurde vor dem Neuladen gespeichert.');
    expect(sessionView({ ...s, adoptedSavedCount: 2 }).note).toBe('2 Episoden wurden vor dem Neuladen gespeichert.');
    expect(v.sum).toEqual({ left: '3 von 3 Episoden', right: 'Gesamt 0:32 min' });
    expect(v.rows[0].isNew).toBe(true);
    expect(v.raw).toBe(s);
  });

  it('empty session', () => {
    const v = sessionView(EMPTY_RECORD_SESSION, { numEpisodes: 5 });
    expect(v.rows).toEqual([]);
    expect(v.emptyText).toBe('Noch keine Episode in dieser Sitzung.');
    expect(v.chip).toEqual({ text: '0 gespeichert', ok: false });
    expect(v.sum.left).toBe('0 von 5 Episoden');
  });

  it('every discard label', () => {
    for (const [outcome, label] of [['redo', 'Wiederholt, verworfen'], ['collision', 'Kollision, verworfen'],
      ['drop', 'Bildverlust, verworfen'], ['ended', 'Beim Beenden verworfen']]) {
      const v = sessionView({ ...EMPTY_RECORD_SESSION, episodes: [{ n: 1, outcome, durationS: 3, wallMs: NOW }] });
      expect(v.rows[0].title).toBe(label);
    }
  });
});

// The robot's own sentences (record_texts_de.py), as the robot sends them.
const LOST = (n) => `Episode ${n} wurde nicht gespeichert.`;
const AGAIN = ' Prüfe, ob noch genug Speicher frei ist, und nimm sie neu auf.';
const EARLIER = ' Alle Episoden davor sind gesichert; du kannst sie im Tab Daten hochladen.';

describe('an episode whose save failed (2026-12-23): the dataset is whole without it', () => {
  const taken = (n) => Array.from({ length: n }, (_, i) => (
    { n: i + 1, outcome: 'saved', durationS: 20, wallMs: NOW - 60000 + i, early: false }));
  const lost = (n, patch = {}) => session({ state: 'episode_lost', message: LOST(n) + AGAIN + (n > 1 ? EARLIER : '') }, {
    savedCount: n, episodes: taken(n), ...patch });

  it('the card closes the dataset, names the episode and claims no failed upload', () => {
    const c = finishSteps(lost(3));
    expect(c.title).toBe('Episode 3 fehlt');
    expect(c.eyebrow).toBe('Mit Fehler beendet');
    expect(states(c)).toEqual(['finalize:done', 'upload:skipped', 'register:skipped']);
    expect(c.note).toBe(LOST(3) + AGAIN + EARLIER);
    expect(c.savedAs).toEqual({ label: F.savedLocal, repoId: REPO });
    expect(actionIds(c)).toEqual(['newRecording']);
  });

  it('the very first one: nothing is saved, and nothing says so', () => {
    const c = finishSteps(lost(1));
    expect(c.title).toBe('Episode 1 fehlt');
    expect(c.savedAs).toBeNull();
    expect(sessionView(lost(1)).chip).toEqual({ text: '0 gespeichert', ok: false });
  });

  it('its row says so, the others stay saved, and it counts nowhere', () => {
    const v = sessionView(lost(3), { nowWallMs: NOW });
    expect(v.rows.map((r) => [r.num, r.title, r.sub.split(' · ')[0]])).toEqual([
      ['–', 'Nicht gespeichert', 'Episode 3'], ['2', 'Episode 2', 'Gespeichert'], ['1', 'Episode 1', 'Gespeichert']]);
    expect(v.chip.text).toBe('2 gespeichert');
    expect(v.sum).toEqual({ left: '2 von 3 Episoden', right: 'Gesamt 0:40 min' });
  });

  it('the same row when the save itself raised, or when its files could not be removed', () => {
    const raised = lost(3, { errorText: `Aufnahme gestoppt: ${LOST(3)}${AGAIN} ${ERROR_STOP_SAVED_DE}` });
    raised.finish = { ...EMPTY_FINISH, state: 'stopped_error', endedAt: NOW };
    expect(sessionView(raised).rows[0].title).toBe('Nicht gespeichert');
    expect(finishSteps(raised).note).toBe(`Aufnahme gestoppt: ${LOST(3)}${AGAIN}`);
    const held = lost(3);
    held.finish = { ...held.finish, state: 'finalize_failed',
      message: `Datensatz konnte nicht abgeschlossen werden: ${LOST(3)} Öffne den Tab Daten und wähle dort „Reparieren“.` };
    expect(sessionView(held).rows.map((r) => r.sub.split(' · ')[0])).toEqual([
      'Episode 3', 'Aufgenommen, Datensatz nicht abgeschlossen', 'Aufgenommen, Datensatz nicht abgeschlossen']);
    expect(finishSteps(held).title).toBe('Datensatz nicht abgeschlossen');
  });
});

describe('sessionView, round 7: an incomplete dataset', () => {
  const rows = (finish, patch = {}) => sessionView(session(finish, {
    episodes: [
      { n: 1, outcome: 'saved', durationS: 20, wallMs: NOW - 60000, early: false },
      { n: 2, outcome: 'saved', durationS: 8, wallMs: NOW - 30000, early: true },
    ],
    ...patch,
  }), { nowWallMs: NOW }).rows.map((r) => r.sub);

  it('a failed finalize marks every saved row', () => {
    const subs = rows({ state: 'finalize_failed', message: 'Datensatz konnte nicht abgeschlossen werden …' });
    expect(subs.every((t) => t.startsWith('Aufgenommen, Datensatz nicht abgeschlossen'))).toBe(true);
  });

  it('an error stop whose finalize failed marks them too; a safe one does not', () => {
    const bad = rows({ state: 'stopped_error' }, { errorText: `Gestoppt. ${ERROR_STOP_INCOMPLETE_DE}` });
    expect(bad.every((t) => t.startsWith('Aufgenommen, Datensatz nicht abgeschlossen'))).toBe(true);
    const ok = rows({ state: 'stopped_error' }, { errorText: `Gestoppt. ${ERROR_STOP_SAVED_DE}` });
    expect(ok.some((t) => t.includes('nicht abgeschlossen'))).toBe(false);
  });
});
