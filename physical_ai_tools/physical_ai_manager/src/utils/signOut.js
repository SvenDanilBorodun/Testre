// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.
//
// THE sign-out. One thunk, every caller, no ordering for anyone to get wrong.
//
// It replaces six hand-written copies of the same four-step sequence spread
// over five files (StudentApp ×1, WebApp ×2, TrainingPage ×1, InferencePage ×1,
// useMeProfile ×1), whose ORDER was documented as prose in two other modules
// and enforced nowhere.
//
// THE ORDERING RULE: everything LOCAL and SYNCHRONOUS completes before the
// first remote await, and each remote call's own failure is handled rather than
// assumed away. There are TWO awaits since 042: the revoke
// (`supabase.auth.signOut()`), then the robot's token clear, bounded by
// CLEAR_BOUND_MS (started before the revoke, so the two overlap). Each await is
// a window in which the whole document keeps running — every timer, socket
// callback and pending promise — so anything left on the far side of them is
// state the previous student's browser can re-establish while the sign-out is
// still in flight; hence the second scrub after both.
//
//   1. `endCloudInferenceOnLogout` FIRST, and it is the ONE step that must
//      precede the revoke for a reason of its own: the keepalive
//      `POST /inference/sessions/{id}/end` that ends a reserved or running
//      cloud session is authenticated with the JWT step 4 revokes. The token
//      is read out of `getState()` before anything resets, so step 2 cannot
//      invalidate it.
//   2. `session/signedOut` — the in-memory half, and the half that was missing.
//      `clearStudentScopedStorage` deletes `edubotics_userId` from
//      localStorage, but `state.tasks.taskInfo.userId` is untouched, and
//      `useRosServiceCaller` sends exactly that value as `user_id` on
//      START_RECORD. Storage-only meant the next student recorded under the
//      previous student's Hugging Face account — and their first keystroke in
//      the recording form (then InfoPanel, now the Aufnahme page's TaskCard via
//      useRecordController) re-dispatched `setTaskInfo`, whose reducer
//      re-persists a truthy `userId`, writing the deleted key straight back.
//      It runs BEFORE the awaits, not after: while `auth.isAuthenticated` was
//      still true and storage was already scrubbed, one `/task/status` tick
//      (~2 s cadence, against a revoke of hundreds of ms) re-adopted the id
//      into Redux AND back into storage, and the reload then re-hydrated it.
//   3. the storage scrub, so it cannot be skipped by a signOut that throws or
//      by a navigation the auth-state change fires.
//   4. `supabase.auth.signOut()` — AWAITED, and its RESULT is read.
//      `@supabase/auth-js::_signOut` returns `{ error }` and skips
//      `_removeSession()` for any admin-signOut status other than 404/401/403:
//      the promise RESOLVES, nothing throws, and `sb-<ref>-auth-token`
//      SURVIVES. A captive portal answering 502 is the realistic classroom
//      case, and the reload would then restore the previous student's session
//      while presenting a completed handover. `scope: 'local'` is not an
//      escape hatch — `_signOut` calls `admin.signOut()` before it looks at
//      the scope. So a reported failure sweeps the key itself.
//   5. the robot's token slot clear is awaited (bounded) — see below — and the
//      scrub runs AGAIN, for whatever the two await windows re-persisted.
//   6. Orange Pi only: the ROBOT session ends (features/piAuth,
//      `endPiSessionOnLogout`, a keepalive POST that survives the reload, NOT
//      awaited). It is the last remote step on purpose: the token-slot clear of
//      step 5 runs over rosbridge, and if that websocket has to be re-opened
//      its gate needs the robot session still alive. Ending it any earlier
//      would let a dropped socket keep the previous student's token on the
//      robot. Its local half — this browser treats the robot as locked — is
//      synchronous, so nothing in this document can still use the session.
//
// THE ROBOT'S TOKEN SLOT. The student's Hugging-Face token lives in ONE slot on
// the robot (features/hfToken/robotChannel), and the next student at a shared PC
// must not find it there. The clear is STARTED right after the cloud session's
// end and before anything else, so it overlaps the revoke instead of adding to it; it is
// AWAITED only after the revoke, for at most CLEAR_BOUND_MS (2 s), and every
// failure is swallowed — a robot that is gone, busy (recording or uploading) or
// slow must never keep a student signed in. A clear the robot refused because
// it was busy is remembered by the node and applied once it is idle
// (physical_ai_server.py::_apply_pending_hf_token_clear); a clear that never
// reached the robot leaves the token in the slot until the next login
// reconciles it, and Aufnahme refuses Start until the robot holds the NEW
// student's token.
//
// Step 2 is ONE action every slice answers for itself
// (`features/session/sessionActions`), not a list of resets kept here: a list
// in this file is a list of "which slices hold student data" maintained by the
// file that owns none of them.
//
// THE RELOAD is the completeness backstop, and it is deliberately not
// unconditional — see `reload` below.

import { supabase } from '../lib/supabaseClient';
import { signedOut } from '../features/session/sessionActions';
import { endCloudInferenceOnLogout } from '../features/cloudInference/controller';
import { CLEAR_BOUND_MS, clearRobotHfToken } from '../features/hfToken/robotChannel';
import { forgetVormachenCopy } from '../components/Workshop/code/vormachenClipboard';
import { endPiSessionOnLogout } from '../features/piAuth/piAuth';
import { clearStudentScopedStorage, clearSupabaseSessionKeys } from './sessionScope';

// Begin clearing the robot's token slot and hand back a promise that NEVER
// rejects. `clearRobotHfToken` already promises that; the guard exists because
// this promise is created long before it is awaited (across the revoke), and a
// rejection with no handler attached yet is an unhandled-rejection event.
function startRobotTokenClear() {
  try {
    return Promise.resolve(clearRobotHfToken()).catch(() => false);
  } catch (_) {
    return Promise.resolve(false);
  }
}

// What this browser itself holds of the student: the slices, the one piece of
// student content kept in module memory instead of a slice (the lines Vormachen
// last put on the clipboard, review round 5, nd4: the next student's paste of
// the same text must be ordinary text), and storage.
function dropLocalStudent(dispatch) {
  dispatch(signedOut());
  forgetVormachenCopy();
  clearStudentScopedStorage();
}

/**
 * A DIFFERENT person signed in although nobody pressed „Abmelden": the previous
 * session ended by itself, or another tab replaced it (hooks/useTakeSession.js,
 * in the student app and the teacher web). Drops what a sign-out
 * drops of the previous student, and only that: the revoke would end the NEW
 * login, and the robot's token slot is moved to the new student by
 * useHfTokenSync, which waits while the robot records (a clear sent from here
 * could overtake that push and empty the new student's slot).
 *
 * @param {?string} previousAccessToken the previous student's JWT, which ends
 *                                      their own cloud session if one is open.
 */
export const dropPreviousStudent = (previousAccessToken) => (dispatch) => {
  endCloudInferenceOnLogout(previousAccessToken);
  dropLocalStudent(dispatch);
};

/**
 * Drop every scrap of the signed-in student and end the session.
 *
 * A redux THUNK: the access token comes from `getState()` rather than being
 * threaded through by each call site — several of which used to get it wrong
 * or omit it.
 *
 * The teacher web uses it too. The student-scoped resets are no-ops for a
 * teacher, and the shared-browser-profile argument applies there just as much:
 * on a classroom PC the teacher signs in and out of the same browser the
 * students use. There is deliberately no „Abgemeldet" success toast any more —
 * the reload lands on the login form, which says it better and cannot be
 * missed, and a toast would be destroyed by that reload anyway.
 *
 * @param {object}  opts
 * @param {boolean} opts.reload  reload the page afterwards (default true).
 *                               Pass FALSE from a path that has just shown a
 *                               German toast the student has to read — a
 *                               reload destroys it. That is the only reason to
 *                               pass false.
 * @returns {Function} a thunk; `dispatch(...)` returns a Promise<void>.
 */
export const signOutStudent = ({ reload = true } = {}) => async (dispatch, getState) => {
  const state = getState() || {};
  const accessToken = state.auth?.session?.access_token ?? null;

  // Cloud-Inferenz: end a reserved or running cloud session with the
  // still-valid JWT (a keepalive POST …/end) and reset the module-level
  // controller synchronously, so the next student finds no session of ours.
  endCloudInferenceOnLogout(accessToken);
  // Started now, awaited after the revoke (see „THE ROBOT'S TOKEN SLOT").
  const hfClear = startRobotTokenClear();
  dropLocalStudent(dispatch);

  let revokeFailed = false;
  try {
    const result = await supabase.auth.signOut();
    // A resolved promise carrying an `error` is auth-js reporting that it gave
    // up BEFORE `_removeSession()` — see step 4 in the header. Treated exactly
    // like a throw.
    revokeFailed = Boolean(result && result.error);
  } catch (_) {
    revokeFailed = true;
  }
  if (revokeFailed) {
    clearSupabaseSessionKeys();
  }
  // Wait for the robot's answer, but never longer than the bound: the sign-out
  // is local first and this is a courtesy to the NEXT student, not a gate.
  let boundTimer;
  const bound = new Promise((resolve) => { boundTimer = setTimeout(resolve, CLEAR_BOUND_MS); });
  try {
    await Promise.race([hfClear, bound]);
  } catch (_) {
    /* swallowed on purpose */
  } finally {
    clearTimeout(boundTimer);
  }
  // Both await windows are over; re-scrub. Redux was already clean and the
  // `/task/status` adopt is identity-gated, but `setTaskInfo` re-persists a
  // truthy `userId` from whatever object ITS caller captured, and every pending
  // handler in the document survived the awaits. Closing the window costs five
  // `removeItem` calls; reasoning about which callers are still alive does not
  // stay correct.
  clearStudentScopedStorage();
  // Step 6 (Orange Pi): end the ROBOT session — after the token-slot clear,
  // which may have needed it to re-open rosbridge. Keepalive, never awaited,
  // never throws; a no-op off a Pi.
  try {
    endPiSessionOnLogout();
  } catch (_) {
    /* the sign-out never fails on the robot's account */
  }

  if (!reload) return;
  // The blunt-but-complete step, and the reason the broadcast does not have to
  // reach every last derived value: a fresh document re-runs every slice's
  // module-level `localStorage.getItem` seed against the storage this function
  // just scrubbed, and drops every timer, poll and websocket closure still
  // holding the old session. On a shared classroom kiosk a sign-out happens
  // once a lesson, so the cost is one page load at exactly the moment the
  // student is leaving. It is a BACKSTOP, never the mechanism — a student can
  // end up here with no reload at all (StudentApp's `handoverStarted` names the
  // two routes), and everything above has to be complete on its own by then.
  // try/catch because an embedded host may refuse navigation.
  try {
    if (typeof window !== 'undefined' && window.location
        && typeof window.location.reload === 'function') {
      window.location.reload();
    }
  } catch (_) {
    /* navigation refused — the broadcast above is what remains */
  }
};

/**
 * WHY a sign-out is refused right now, or null. German text per reason, because
 * a disabled control with no explanation reads as a broken app.
 *
 * Frozen and exported so the wording lives beside the decision instead of in
 * the component that renders it.
 */
export const LOGOUT_BLOCK_TITLES_DE = Object.freeze({
  task: 'Abmelden nicht möglich, solange eine Aufnahme oder Inferenz läuft — bitte zuerst beenden.',
  workflow:
    'Abmelden nicht möglich, solange ein Programm im Roboter Studio läuft — bitte zuerst stoppen.',
  // Names the ESCAPE, because „bitte zuerst abschließen" alone can be advice a
  // student cannot take. The calibration branch is true while the robot says an
  // arm check or the handheld lens capture runs
  // (selectCalibrationHasUnsolvedCaptures reads the robot's calibration state,
  // spec 40 S8). A student holding no calibration target cannot finish the
  // handheld capture. The escape is real and reachable: the block is ANDed with
  // being on „Roboter Studio", and the calibration panel renders in the page
  // rather than as a fixed overlay, so the nav rail stays clickable throughout
  // (and the panel offers „Abbrechen"). The guard itself is deliberately NOT
  // weakened — a reload mid-capture must still not happen by accident.
  calibration:
    'Abmelden nicht möglich, solange die Kalibrierung läuft — bitte zuerst '
    + 'abschließen. Wenn das gerade nicht geht: „Roboter Studio" verlassen und '
    + 'z. B. auf „Start" wechseln, dann kannst du dich abmelden.',
});

// Asked before a sign-out with unsaved work in Roboter Studio. The draft stays
// on THIS PC and comes back after the next login here; no other PC has it.
export const LOGOUT_UNSAVED_DE =
  'Dein Programm im Roboter Studio hat Änderungen, die nicht gespeichert sind. '
  + 'An einem anderen PC sind sie nicht da. Trotzdem abmelden?';

/**
 * Pure decision: `'task' | 'workflow' | 'calibration' | null`.
 *
 * `robotLinkLive` gates ALL THREE, and that is the load-bearing part. Every
 * input below is written only by a rosbridge message — `taskStatus.running` by a
 * `/task/status` tick, `workshop.runState` by a `/workflow/status` tick — and
 * NOTHING clears them when the socket dies (`resetTaskStatus` exists and is
 * dispatched nowhere; the heartbeat watchdog writes only `heartbeatStatus`). So
 * a drop while the last tick said RECORDING used to leave „Abmelden" disabled
 * for the life of the document, telling the student in German to stop a
 * recording they can no longer reach — on the shared classroom PC this whole
 * mechanism exists to let them hand over.
 *
 * A stale report is not evidence, so the gate keys on whether the report can
 * still be OBSERVED. The alternative — clearing `running` on the
 * connected→disconnected edge — was rejected: `taskStatus.running` is read by
 * `beforeunload`, by the Aufnahme page (useRecordController) and InferencePanel
 * editability gates and by the recording page, and the server-side recorder keeps
 * recording whether or not the
 * browser can see it, so publishing "no task is running" to all of them would
 * be a lie told to widen one button's availability.
 *
 * Roboter Studio activity is `state.workshop`, never `tasks.taskStatus` — the
 * two are separate surfaces and a guard that checks one misses the other.
 */
export function logoutBlockReason({
  robotLinkLive,
  taskRunning,
  workflowRunning,
  calibrationCapturing,
}) {
  if (!robotLinkLive) return null;
  if (taskRunning) return 'task';
  if (workflowRunning) return 'workflow';
  if (calibrationCapturing) return 'calibration';
  return null;
}

export default signOutStudent;
