/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */

// The calibration panel's one decision (spec 40 S4, S8), pure: the robot's
// /edubotics/calibration_state → the view, its sentence and the actions it
// offers. The STATE decides the view (the robot is the authority on where the
// calibration stands); the CODE decides only which way out is offered beside
// it. Nothing heard yet is „wird geprüft", never „nicht kalibriert".
//
// The states, the version and the steps equal the calibration service's
// (autocal/service.py; robotis_ai_setup/tests/test_calibration_state_lockstep.py).

import {
  CALIBRATION_DE,
  CALIBRATION_NOTES_DE,
  CALIBRATION_PREVIEW_TOPIC,
  CALIBRATION_SENTENCES_DE,
  HANDHELD_QUALITY_DE,
  HANDHELD_RUNNING_ENOUGH_DE,
  fillDe,
} from './calibrationCopy';

export const CALIBRATION_STATE_VERSION = 1;

export const CALIBRATION_STATES = Object.freeze(['ok', 'blocked', 'needs_arm_check', 'arm_check_running',
  'confirm_target_removed', 'handheld_running', 'unknown']);

// /calibration/start's steps (StartCalibration.step). HOME is the way to the
// Grundstellung, where the arm check starts (X-TARGETSTART). SKIP_ARM_CHECK
// measures only the camera, at the mat, with a measured lens: the arm does
// not move and is not measured (owner request 2026-11-29). HANDHELD_SKIP_SPOT
// is „Diesen Platz überspringen" while „Kamera mit der Tafel vermessen" runs.
export const CALIBRATION_STEPS = Object.freeze({
  MAT_CHECK: 'mat_check',
  ARM_CHECK: 'arm_check',
  TARGET_REMOVED: 'target_removed',
  HANDHELD: 'handheld',
  HOME: 'home',
  SKIP_ARM_CHECK: 'skip_arm_check',
  HANDHELD_SKIP_SPOT: 'handheld_skip_spot',
});

export const VIEWS = Object.freeze({
  CHECKING: 'checking',
  OK: 'ok',
  BLOCKED: 'blocked',
  NEEDS_ARM_CHECK: 'needs_arm_check',
  ARM_CHECK_RUNNING: 'arm_check_running',
  CONFIRM_TARGET_REMOVED: 'confirm_target_removed',
  HANDHELD_RUNNING: 'handheld_running',
});

const VIEW_OF_STATE = Object.freeze({
  ok: VIEWS.OK,
  blocked: VIEWS.BLOCKED,
  needs_arm_check: VIEWS.NEEDS_ARM_CHECK,
  arm_check_running: VIEWS.ARM_CHECK_RUNNING,
  confirm_target_removed: VIEWS.CONFIRM_TARGET_REMOVED,
  handheld_running: VIEWS.HANDHELD_RUNNING,
  unknown: VIEWS.CHECKING,
});

// A blocked mat check whose own sentence ends in „… den Arm-Check starten":
// the button is offered beside „Erneut prüfen".
const BLOCKED_CODES_OFFERING_ARM_CHECK = new Set(['mat_not_flat', 'inconsistent', 'tower_displaced']);
// A lens or fit gate offers the handheld lens step (S4), and so does its own failure.
const CODES_OFFERING_HANDHELD = new Set(['lens', 'rms', 'handheld_failed']);

const isObject = (v) => !!v && typeof v === 'object' && !Array.isArray(v);
const finite = (v) => typeof v === 'number' && Number.isFinite(v);

// The skip's two facts (the robot's state key `skip`): a measured lens a skip
// could hold fixed exists; the robot measures against a camera-only record, so
// it runs without an arm check. A robot from before the skip sends no key.
function skipOf(raw) {
  if (!isObject(raw)) return null;
  return { lens_ready: raw.lens_ready === true, active: raw.active === true };
}

/**
 * One state payload (std_msgs/String data) → a normalised object, or null for
 * anything this page cannot trust: a malformed message leaves the panel on
 * „wird geprüft", never on a guessed state.
 */
export function parseCalibrationState(data) {
  if (typeof data !== 'string' || !data) return null;
  let raw;
  try {
    raw = JSON.parse(data);
  } catch {
    return null;
  }
  if (!isObject(raw) || raw.v !== CALIBRATION_STATE_VERSION) return null;
  if (!CALIBRATION_STATES.includes(raw.state)) return null;
  return {
    v: raw.v,
    state: raw.state,
    code: typeof raw.code === 'string' ? raw.code : '',
    message_de: typeof raw.message_de === 'string' ? raw.message_de : '',
    notes: Array.isArray(raw.notes) ? raw.notes.filter((n) => typeof n === 'string') : [],
    camera: isObject(raw.camera) ? raw.camera : null,
    arm_check: isObject(raw.arm_check) ? raw.arm_check : null,
    handheld: isObject(raw.handheld) ? raw.handheld : null,
    quality: isObject(raw.quality) ? raw.quality : null,
    fixture: isObject(raw.fixture) ? raw.fixture : null,
    droop_warning: isObject(raw.droop_warning) ? raw.droop_warning : null,
    mat_check: isObject(raw.mat_check) ? raw.mat_check : null,
    skip: skipOf(raw.skip),
  };
}

/** Only `ok` unlocks Roboter Studio on the real robot. */
export function isCalibrated(state) {
  return !!state && state.state === 'ok';
}

/** An arm check or the handheld capture is under way (leaving would throw it away). */
export function isCapturing(state) {
  return !!state && (state.state === 'arm_check_running' || state.state === 'handheld_running');
}

function deNumber(value, digits) {
  return value.toLocaleString('de-DE', { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

// The robot's sentence when it sent one, else the page's copy with the fields it knows.
function sentenceOf(state) {
  if (!state || state.state === 'unknown') {
    return state && state.message_de ? state.message_de : CALIBRATION_DE.CHECKING;
  }
  if (state.message_de) return state.message_de;
  let template = CALIBRATION_SENTENCES_DE[state.code];
  if (!template) return CALIBRATION_DE.CHECKING;
  const arm = state.arm_check || {};
  const hand = state.handheld || {};
  // From the required photo on the robot no longer counts toward a goal (texts_de.handheld_running_de).
  if (state.code === 'handheld_running' && finite(hand.photos) && finite(hand.photos_needed)
      && hand.photos >= hand.photos_needed) {
    template = HANDHELD_RUNNING_ENOUGH_DE;
  }
  const mat = state.mat_check || {};
  const readings = [mat.lens_offset_mm, mat.lens_drift_mm].filter(finite);
  let n = finite(arm.poses) ? arm.poses : null;
  if (state.code === 'handheld_running') n = finite(hand.photos_needed) ? hand.photos_needed : null;
  return fillDe(template, {
    i: finite(arm.pose) ? arm.pose : null,
    n,
    k: finite(hand.photos) ? hand.photos : (finite(hand.views) ? hand.views : null),
    mm: readings.length ? deNumber(Math.max(...readings), 1) : null,
    quality: HANDHELD_QUALITY_DE[hand.quality] || null,
  });
}

function progressOf(state) {
  const arm = state && state.arm_check;
  if (!arm || !finite(arm.pose) || !finite(arm.poses) || arm.poses <= 0) return null;
  return { pose: arm.pose, poses: arm.poses, captured: finite(arm.captured) ? arm.captured : 0 };
}

const TILT_EDGES = ['left', 'right', 'top', 'bottom'];
const isPair = (s) => Array.isArray(s) && s.length === 2 && s.every(finite);

// The next need the robot names: an area [col, row], a tilt edge, near, far or more photos.
function nextOf(raw) {
  if (!isObject(raw) || typeof raw.kind !== 'string') return null;
  if (raw.kind === 'area') return isPair(raw.area) ? { kind: 'area', area: raw.area } : null;
  if (raw.kind === 'tilt') return TILT_EDGES.includes(raw.edge) ? { kind: 'tilt', edge: raw.edge } : null;
  if (['near', 'far', 'more'].includes(raw.kind)) return { kind: raw.kind };
  return null;
}

// The live picture: streamed only for the one topic the calibration service publishes.
function previewOf(raw) {
  if (!isObject(raw) || raw.topic !== CALIBRATION_PREVIEW_TOPIC) return null;
  return { topic: raw.topic, width: finite(raw.width) ? raw.width : 960, height: finite(raw.height) ? raw.height : 540 };
}

// „Kamera mit der Tafel vermessen" (handheld.Capture.progress): the plan's spots (each with its state, its
// footprint on the table and where it faces, for the page's sketches), the current spot, its ghost in capture
// pixels, the last look's match and the picture's turn for a student in front of the robot. A malformed entry is
// dropped, a ghost that is not whole is none, never guessed.
const SPOT_KINDS = ['flat', 'stand'];
const SPOT_STATUSES = ['open', 'active', 'done', 'skipped'];
const MATCHES = ['none', 'partial', 'plate_seen', 'off', 'close', 'in_place'];
const pairsOf = (a, n) => Array.isArray(a) && a.length === n && a.every(isPair);

function planEntryOf(e) {
  if (!isObject(e) || typeof e.name !== 'string' || !SPOT_KINDS.includes(e.kind) || typeof e.label_de !== 'string'
    || !SPOT_STATUSES.includes(e.status) || !pairsOf(e.footprint, 4)
    || !(e.facing_deg === null || finite(e.facing_deg))) return null;
  return { name: e.name, kind: e.kind, label: e.label_de, status: e.status, footprint: e.footprint,
    facingDeg: e.facing_deg };
}

function ghostOf(g) {
  if (!isObject(g) || !pairsOf(g.sheet, 4) || !(g.foot === null || pairsOf(g.foot, 2))
    || !Array.isArray(g.image) || g.image.length !== 2 || !g.image.every((v) => finite(v) && v > 0)) return null;
  return { spot: typeof g.spot === 'string' ? g.spot : '', kind: SPOT_KINDS.includes(g.kind) ? g.kind : 'flat',
    sheet: g.sheet, foot: g.foot, image: g.image };
}

function tablePlanOf(h) {
  const plan = h.plan.map(planEntryOf).filter(Boolean);
  return {
    plan,
    // No spot left open: the capture has ended and the robot solves (service.py
    // sets `run.solving`, stops the looks and keeps publishing this state, with
    // its `preview`, until the result). The page pauses the live picture meanwhile.
    captureComplete: h.spot === null && plan.length > 0
      && plan.every((e) => e.status === 'done' || e.status === 'skipped'),
    spot: finite(h.spot) ? h.spot : null,
    ghost: ghostOf(h.ghost),
    match: MATCHES.includes(h.match) ? h.match : 'none',
    viewRotationDeg: h.view_rotation_deg === 0 || h.view_rotation_deg === 180 ? h.view_rotation_deg : 180,
    photos: finite(h.photos) ? h.photos : 0,
    photosNeeded: finite(h.photos_needed) ? h.photos_needed : 0,
  };
}

// The Kamera-Tafel's progress: on the table (above, `plan`), or — a robot from 2.41.4 to 2.41.6 — held in front of
// the camera: photos, the areas the corners reached, the tilts, near and far, the next need. Both carry the
// robot's hint line and the live picture. A robot from before 2.41.4 sends only the plate's views and cells
// (`views`, `filled`), which the page still draws as its grid.
function handheldOf(state) {
  const h = state && state.handheld;
  if (!h || !(finite(h.views) || finite(h.photos))) return null;
  const grid = Array.isArray(h.grid) && h.grid.length === 2 && h.grid.every(finite) ? h.grid : [4, 3];
  const out = {
    views: finite(h.views) ? h.views : h.photos,
    viewsNeeded: finite(h.views_needed) ? h.views_needed : 18,
    cells: finite(h.cells) ? h.cells : 0,
    cellsNeeded: finite(h.cells_needed) ? h.cells_needed : 9,
    cols: grid[0],
    rows: grid[1],
    filled: Array.isArray(h.filled)
      ? h.filled.filter((s) => Array.isArray(s) && s.length === 3 && s.every(finite))
      : [],
    preview: previewOf(h.preview),
    hint: isObject(h.hint) && typeof h.hint.message_de === 'string' && h.hint.message_de
      ? { code: typeof h.hint.code === 'string' ? h.hint.code : '', message: h.hint.message_de } : null,
  };
  if (finite(h.photos)) {
    const tilts = isObject(h.tilts) ? h.tilts : {};
    Object.assign(out, {
      photos: h.photos,
      photosNeeded: finite(h.photos_needed) ? h.photos_needed : 15,
      areasDone: Array.isArray(h.areas_done) ? h.areas_done.filter(isPair) : [],
      tilts: Object.fromEntries(TILT_EDGES.map((e) => [e, finite(tilts[e]) ? tilts[e] : 0])),
      tiltPhotos: finite(h.tilt_photos) ? h.tilt_photos : 1,
      near: finite(h.near) ? h.near : 0,
      far: finite(h.far) ? h.far : 0,
      distancePhotos: finite(h.distance_photos) ? h.distance_photos : 2,
      next: nextOf(h.next),
      // A robot from 2.41.4 to 2.41.6 sends `next: null` exactly when its set
      // is complete (handheld.next_need), i.e. while it solves; a malformed
      // `next` is not taken for that.
      captureComplete: h.next === null,
    });
  }
  if (Array.isArray(h.plan)) Object.assign(out, tablePlanOf(h));
  return out;
}

function detailsOf(state) {
  const q = (state && state.quality) || {};
  const m = (state && state.mat_check) || {};
  const rows = [];
  const add = (label, value, format) => {
    if (finite(value)) rows.push({ label, value: format(value) });
  };
  const px = (v) => `${deNumber(v, 2)} px`;
  const mm = (v) => `${deNumber(v, 1)} mm`;
  add(CALIBRATION_DE.DETAIL_POSES, q.poses_used, (v) => String(Math.round(v)));
  add(CALIBRATION_DE.DETAIL_RMS, q.rms_px, px);
  add(CALIBRATION_DE.DETAIL_HOLDOUT, q.holdout_rms_px, px);
  add(CALIBRATION_DE.DETAIL_P95, q.holdout_p95_mm, mm);
  add(CALIBRATION_DE.DETAIL_TAGS, finite(m.tags_seen) ? m.tags_seen : q.field_tags, (v) => String(Math.round(v)));
  add(CALIBRATION_DE.DETAIL_SHARPNESS, finite(m.sharpness) ? m.sharpness : q.sharpness, (v) => String(Math.round(v)));
  add(CALIBRATION_DE.DETAIL_LENS_OFFSET, m.lens_offset_mm, mm);
  add(CALIBRATION_DE.DETAIL_LENS_ALONG, m.lens_along_mm, mm);
  add(CALIBRATION_DE.DETAIL_LENS_DRIFT, m.lens_drift_mm, mm);
  return rows.length ? rows : null;
}

/**
 * The panel's view of a state (null = nothing heard yet): `view` (VIEWS), the
 * `sentence`, what it offers (`canRecheck`, `canStartArmCheck`,
 * `canStartHandheld`, `canConfirmTargetRemoved`, `canStop`,
 * `canCancelHandheld`, `canSkipArmCheck` — wherever the arm check is offered
 * but the robot is not `ok`, and only from a robot that knows the skip), the
 * skip's facts (`skipLensReady`, `skipped`: the robot runs without an arm
 * check), the arm check's `progress`, the `handheld` capture, the `notes` and
 * the `droop` warning as sentences, and the `details` rows.
 */
export function calibrationView(state) {
  const view = state ? VIEW_OF_STATE[state.state] || VIEWS.CHECKING : VIEWS.CHECKING;
  const code = state ? state.code : '';
  const settled = view === VIEWS.OK || view === VIEWS.BLOCKED || view === VIEWS.NEEDS_ARM_CHECK;
  const droop = state && state.droop_warning;
  const skip = state ? state.skip : null;
  const armCheckOffered = view === VIEWS.NEEDS_ARM_CHECK
    || (view === VIEWS.BLOCKED && BLOCKED_CODES_OFFERING_ARM_CHECK.has(code));
  return {
    view,
    state: state ? state.state : null,
    code,
    sentence: sentenceOf(state),
    canRecheck: settled || view === VIEWS.CHECKING,
    canStartArmCheck: view === VIEWS.OK || armCheckOffered,
    canSkipArmCheck: armCheckOffered && !!skip,
    skipLensReady: !!skip && skip.lens_ready,
    skipped: !!skip && skip.active,
    canStartHandheld: view === VIEWS.NEEDS_ARM_CHECK && CODES_OFFERING_HANDHELD.has(code),
    canConfirmTargetRemoved: view === VIEWS.CONFIRM_TARGET_REMOVED,
    // A finished arm check that waits for its file can no longer be stopped.
    canStop: view === VIEWS.ARM_CHECK_RUNNING && state?.code !== 'arm_check_saving',
    canCancelHandheld: view === VIEWS.HANDHELD_RUNNING,
    progress: progressOf(state),
    handheld: handheldOf(state),
    notes: state ? state.notes.filter((n) => n in CALIBRATION_NOTES_DE).map((n) => CALIBRATION_NOTES_DE[n]) : [],
    droop: droop && typeof droop.message_de === 'string' && droop.message_de ? droop.message_de : null,
    details: state ? detailsOf(state) : null,
  };
}
