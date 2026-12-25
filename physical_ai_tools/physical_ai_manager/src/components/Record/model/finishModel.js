// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.

// The end of a session (spec §3.11) and „Diese Sitzung" (§3.10), as the
// FinishCard and SessionCard draw them. Pure.
//
// finishSteps → {visible, state, eyebrow, title, note, steps, barPct, savedAs, hint, actions}
//   steps: [{key: 'finalize'|'upload'|'register', label, state, detail, pct}]
//   state: 'done' | 'now' | 'failed' | 'skipped' | 'unknown' | '' (still to come);
//   step 3 is 'failed' / 'skipped' when the cloud registration failed / was
//   skipped after a successful upload (V2-5)
// sessionView → {title, chip, rows, emptyText, note, sum, raw}

import { ERROR_STOP_INCOMPLETE_DE, ERROR_STOP_SAVED_DE, lostEpisodeIn } from '../../../features/tasks/recordSession';
import { datasetRepoId, safeTaskName } from '../../../utils/datasetName';
import { formatMinSec } from '../../../utils/recordTaskInfo';
import RECORD_COPY, { clockDe } from './recordCopy';

/** No upload status this long after the end (and the link was fine): it never began. */
export const UPLOAD_START_GRACE_MS = 15000;

const F = RECORD_COPY.finish;
const S = RECORD_COPY.session;

const HIDDEN = Object.freeze({
  visible: false, state: 'idle', eyebrow: '', title: '', note: '', steps: [], barPct: null,
  savedAs: null, hint: '', actions: [],
});

function uploadLabel(privateMode) {
  if (privateMode === true) return F.stepUploadPrivate;
  if (privateMode === false) return F.stepUploadPublic;
  return F.stepUpload;
}

/** The dataset's id as the robot wrote it (the upload id, or the local name). */
export function datasetIdOf(session) {
  const f = session?.finish || {};
  if (f.repoId) return f.repoId;
  if (f.expectedRepoId) return f.expectedRepoId;
  const snap = session?.snapshot || {};
  if (snap.userId) return datasetRepoId(snap.userId, snap.robotType, snap.taskName);
  if (snap.taskName) return `${snap.robotType || ''}_${safeTaskName(snap.taskName)}`;
  return '';
}

const step = (key, label, state = '', detail = '', pct = '') => ({ key, label, state, detail, pct });

// A failure sentence that already sends the student to the Daten tab needs no
// second „Du kannst den Datensatz später im Tab Daten hochladen." (G-9, Daten
// 2.0): beside the „… später im Tab Daten hochladen" sentences this covers
// „Öffne den Tab Daten …" (a hub that moved, a hub copy that differs — where
// „lade später hoch" would nudge an overwrite) and „Wähle im Tab Daten …"
// (a dataset that is not whole).
export const POINTS_TO_DATEN_TAB = /\b(im|den) Tab Daten\b/;
/** Held back because it was chosen as private: uploading it later in Daten would publish it. */
const HELD_BACK = /auf Hugging Face schon öffentlich/;

/**
 * What an error stop's sentence says about the dataset (D5/F3, round 6):
 * 'saved' (finalized, the saved episodes are safe), 'incomplete' (finalize
 * failed) or '' (nothing was said: nothing saved, or an older robot), and the
 * stop's own reason without that sentence.
 */
export function errorStopParts(text) {
  const raw = String(text || '');
  for (const [kind, sentence] of [['saved', ERROR_STOP_SAVED_DE], ['incomplete', ERROR_STOP_INCOMPLETE_DE]]) {
    if (raw.includes(sentence)) return { kind, reason: raw.replace(sentence, '').trim() };
  }
  return { kind: '', reason: raw.trim() };
}
const NEW = () => ({ id: 'newRecording', label: F.newRecording, variant: 'ghost' });
const TRAINING = () => ({ id: 'toTraining', label: F.toTraining, variant: 'primary' });

/** The finish card for `session` (§3.11 table). */
export function finishSteps(session, { nowWallMs = Date.now(), heartbeat = 'connected' } = {}) {
  const f = session?.finish;
  if (!f || f.state === 'idle' || f.state === 'nothing' || f.dismissed) return HIDDEN;
  const k = Number(session.savedCount) || 0;
  // What happened: the repository's own word, else the recorder's, else the student's choice.
  const chosen = session.snapshot ? session.snapshot.privateMode : null;
  const privateMode = f.isPrivate ?? session.privateMode ?? chosen;
  const upLabel = uploadLabel(privateMode);
  // Only earlier private lessons make the recorder private where „Öffentlich" was chosen.
  const why = session.startedHere && chosen === false && session.privateMode === true && privateMode === true
    && ['uploading', 'registering', 'done'].includes(f.state) ? F.staysPrivate : '';
  const base = { visible: true, state: f.state, note: [f.endNote, why].filter(Boolean).join(' '), barPct: null, savedAs: null, hint: '', actions: [] };
  const localSaved = { label: F.savedLocal, repoId: datasetIdOf(session) };

  switch (f.state) {
    case 'finalizing':
      return {
        ...base,
        eyebrow: F.eyebrowRunning,
        title: F.titleRunning(k),
        steps: [step('finalize', F.stepFinalize, 'now'), step('upload', upLabel), step('register', F.stepRegister)],
      };

    case 'uploading': {
      const running = { ...base, eyebrow: F.eyebrowRunning, title: F.titleRunning(k), actions: [NEW()] };
      if (f.linkLost) {
        return {
          ...running,
          steps: [step('finalize', F.stepFinalize, 'done'), step('upload', upLabel, 'unknown', F.unknown),
            step('register', F.stepRegister)],
        };
      }
      const neverBegan = heartbeat === 'connected' && !f.repoId && !(f.uploadPct > 0)
        && Number.isFinite(f.endedAt) && nowWallMs - f.endedAt >= UPLOAD_START_GRACE_MS;
      if (neverBegan) {
        return {
          ...running,
          eyebrow: F.eyebrowDone,
          title: F.titleFailed,
          steps: [step('finalize', F.stepFinalize, 'done'), step('upload', upLabel, 'failed', F.notStarted),
            step('register', F.stepRegister, 'skipped')],
          savedAs: localSaved,
        };
      }
      const pct = Math.max(0, Math.min(100, Math.round(Number(f.uploadPct) || 0)));
      return {
        ...running,
        steps: [step('finalize', F.stepFinalize, 'done'), step('upload', upLabel, 'now', '', F.pct(pct)),
          step('register', F.stepRegister)],
        barPct: pct,
        hint: F.background,
      };
    }

    case 'registering':
      return {
        ...base,
        eyebrow: F.eyebrowRunning,
        title: F.titleRunning(k),
        steps: [step('finalize', F.stepFinalize, 'done'), step('upload', upLabel, 'done'),
          step('register', F.stepRegister, 'now')],
        hint: F.background,
        actions: [NEW()],
      };

    case 'done': {
      const label = privateMode === false ? F.savedPublic : privateMode === true ? F.savedPrivate : F.saved;
      const registerFailed = f.registerState === 'failed' || f.registerState === 'skipped';
      return {
        ...base,
        eyebrow: F.eyebrowDone,
        title: F.titleDone,
        steps: [step('finalize', F.stepFinalize, 'done'), step('upload', upLabel, 'done'),
          // V2-5: a registration that failed or was skipped is not a green check
          step('register', F.stepRegister, registerFailed ? f.registerState : 'done')],
        savedAs: { label, repoId: datasetIdOf(session) },
        hint: registerFailed ? F.registerHint : '',
        actions: [TRAINING(), NEW()],
      };
    }

    case 'upload_failed':
      return {
        ...base,
        eyebrow: F.eyebrowDone,
        title: F.titleFailed,
        steps: [step('finalize', F.stepFinalize, 'done'),
          step('upload', upLabel, 'failed',
            [f.message, POINTS_TO_DATEN_TAB.test(f.message || '') || HELD_BACK.test(f.message || '') ? '' : F.later].filter(Boolean).join(' ')),
          // round 7: it will not happen — skipped, never „still to come"
          step('register', F.stepRegister, 'skipped')],
        savedAs: localSaved,
        actions: [NEW()],
      };

    case 'finalize_failed': {
      // V1-2: the dataset on disk is incomplete — nothing was uploaded and
      // nothing is „bereit".
      const hub = session.snapshot ? session.snapshot.pushToHub !== false : true;
      return {
        ...base,
        eyebrow: F.eyebrowFinalizeFailed,
        title: F.titleFinalizeFailed,
        // The steps that will not happen are skipped, never „still to come".
        steps: [
          step('finalize', F.stepFinalize, 'failed', f.message || ''),
          hub ? step('upload', upLabel, 'skipped') : step('upload', F.stepUpload, 'skipped', F.uploadOff),
          step('register', F.stepRegister, 'skipped'),
        ],
        actions: [NEW()],
      };
    }

    case 'episode_lost': {
      // Its save failed and was taken back: the dataset is closed and whole
      // without it. Nothing was uploaded, the student decides about that.
      const n = lostEpisodeIn(f.message);
      return {
        ...base,
        eyebrow: F.eyebrowFinalizeFailed,
        title: F.titleEpisodeLost(n),
        note: f.message,
        steps: [step('finalize', F.stepFinalize, 'done'), step('upload', upLabel, 'skipped'),
          step('register', F.stepRegister, 'skipped')],
        savedAs: n > 1 ? localSaved : null,
        actions: [NEW()],
      };
    }

    case 'local_done':
      return {
        ...base,
        eyebrow: F.eyebrowDone,
        title: F.titleDone,
        // F4: a session the robot ran without upload says why — once, in the
        // card's note (endNote); the step only says it was off
        steps: [step('finalize', F.stepFinalize, 'done'),
          step('upload', F.stepUpload, 'skipped', f.uploadOff ? F.uploadOffSession : F.uploadOff),
          step('register', F.stepRegister, 'skipped')],
        savedAs: localSaved,
        actions: [NEW()],
      };

    case 'stopped_error': {
      // D5/F3: an error stop finalizes what was saved; the card shows what the
      // robot said about the dataset, never a contradictory red cross.
      const { kind, reason } = errorStopParts(session.errorText);
      const stopped = { ...base, eyebrow: RECORD_COPY.pill.stopped, title: F.titleStopped, note: reason, actions: [NEW()] };
      if (kind === 'saved') {
        return {
          ...stopped,
          steps: [step('finalize', F.stepFinalize, 'done'), step('upload', upLabel, 'skipped', ERROR_STOP_SAVED_DE),
            step('register', F.stepRegister, 'skipped')],
          savedAs: localSaved,
        };
      }
      if (kind === 'incomplete') {
        return {
          ...stopped,
          eyebrow: F.eyebrowFinalizeFailed,
          title: F.titleFinalizeFailed,
          steps: [step('finalize', F.stepFinalize, 'failed', ERROR_STOP_INCOMPLETE_DE), step('upload', upLabel, 'skipped'),
            step('register', F.stepRegister, 'skipped')],
        };
      }
      // Nothing said: nothing was saved (nothing to finalize), or an older
      // robot that did not report it (then the state is unknown).
      return {
        ...stopped,
        steps: [step('finalize', F.stepFinalize, k > 0 ? 'unknown' : 'skipped'), step('upload', upLabel, 'skipped'),
          step('register', F.stepRegister, 'skipped')],
      };
    }

    default:
      return HIDDEN;
  }
}

/** The „Diese Sitzung" card: rows newest first, the chip and the sum line. */
/** Round 7: the session's dataset could not be finalized (its rows say so). */
export function datasetIncomplete(session) {
  const state = session?.finish?.state;
  if (state === 'finalize_failed') return true;
  return state === 'stopped_error' && errorStopParts(session?.errorText).kind === 'incomplete';
}

/** The episode the robot counted and then could not save, or null. */
function lostEpisodeOf(session) {
  const f = session?.finish;
  return f?.state === 'stopped_error' ? lostEpisodeIn(session.errorText) : lostEpisodeIn(f?.message);
}

export function sessionView(session, { numEpisodes = 0, nowWallMs = Date.now() } = {}) {
  const s = session || {};
  const lost = lostEpisodeOf(s);
  const episodes = (Array.isArray(s.episodes) ? s.episodes : [])
    .map((e) => (e.outcome === 'saved' && e.n === lost ? { ...e, outcome: 'lost' } : e));
  const incomplete = datasetIncomplete(s);
  const savedSub = (e, hhmm) => {
    if (incomplete) return S.savedIncomplete(hhmm);
    return e.early ? S.savedEarly(hhmm) : S.saved(hhmm);
  };
  const rows = episodes.map((e, i) => {
    const saved = e.outcome === 'saved';
    const hhmm = clockDe(e.wallMs);
    return {
      key: `${s.id || 0}:${i}`,
      num: saved ? String(e.n) : '–',
      title: saved ? S.episode(e.n) : (S.outcome[e.outcome] || S.outcome.redo),
      sub: saved ? savedSub(e, hhmm) : S.discardedSub(e.n, hhmm),
      duration: formatMinSec(e.durationS),
      discarded: !saved,
      outcome: e.outcome,
      isNew: Number.isFinite(e.wallMs) && nowWallMs - e.wallMs < 1500,
    };
  }).reverse();
  const savedRows = episodes.filter((e) => e.outcome === 'saved');
  const k = savedRows.length;
  const total = Number(s.snapshot?.numEpisodes) || Number(numEpisodes) || 0;
  const savedTotal = lost === null ? Math.max(Number(s.savedCount) || 0, k) : lost - 1;
  return {
    title: S.title,
    chip: { text: S.chip(k), ok: k > 0 },
    rows,
    emptyText: S.empty,
    note: s.adopted && s.adoptedSavedCount > 0 ? S.adopted(s.adoptedSavedCount) : '',
    sum: {
      left: S.sumLeft(savedTotal, total),
      right: S.sumRight(formatMinSec(savedRows.reduce((acc, e) => acc + (Number(e.durationS) || 0), 0))),
    },
    raw: session,
  };
}
